"""End-to-end tests against the running stack: `docker compose up --build -d --wait`."""

import os
import shutil
import subprocess
import time
import uuid

import httpx2
import pytest

API_URL = os.environ.get("API_URL", "http://localhost:8000")
HEADER = 'OPENQASM 3.0;\ninclude "stdgates.inc";\n'
BELL = HEADER + "qubit[2] q;\nbit[2] c;\nh q[0];\ncx q[0], q[1];\nc = measure q;\n"
PENDING = {"status": "pending", "message": "Task is still in progress."}


@pytest.fixture(scope="module")
def api():
    with httpx2.Client(base_url=API_URL, timeout=15) as client:
        try:
            client.get("/health")
        except httpx2.TransportError:
            pytest.skip(f"No API at {API_URL}: run `docker compose up --build -d --wait` first")
        yield client


def submit(api, qasm: str) -> str:
    response = api.post("/tasks", json={"qc": qasm})
    assert response.status_code == 202
    assert response.json()["message"] == "Task submitted successfully."
    return response.json()["task_id"]


def wait_until_done(api, task_id: str, timeout: float = 30) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = api.get(f"/tasks/{task_id}")
        assert response.status_code == 200
        if response.json()["status"] != "pending":
            return response.json()
        assert response.json() == PENDING
        time.sleep(0.2)
    pytest.fail(f"Task {task_id} was still pending after {timeout} s")


def test_bell_circuit_completes(api):
    body = wait_until_done(api, submit(api, BELL))

    assert body["status"] == "completed"
    assert set(body["result"]) == {"00", "11"}
    assert sum(body["result"].values()) == 1024


def test_concurrent_tasks_get_their_own_results(api):
    # Task n flips the qubits that are set in n's binary form, so it must measure exactly n.
    expected = {}
    for n in range(8):
        flips = "".join(f"x q[{bit}];\n" for bit in range(3) if n >> bit & 1)
        qasm = HEADER + f"qubit[3] q;\nbit[3] c;\n{flips}c = measure q;\n"
        expected[submit(api, qasm)] = {f"{n:03b}": 1024}

    for task_id, result in expected.items():
        assert wait_until_done(api, task_id) == {"status": "completed", "result": result}


def test_invalid_qasm_fails_with_reason(api):
    body = wait_until_done(api, submit(api, "this is not QASM"))

    assert body["status"] == "failed"
    assert body["message"].startswith("Invalid QASM3: syntax error at line 1")


def test_malformed_request_is_rejected(api):
    assert api.post("/tasks", json={"circuit": BELL}).status_code == 422


def test_unknown_task_is_not_found(api):
    response = api.get(f"/tasks/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"status": "error", "message": "Task not found."}


def compose(*args: str) -> None:
    subprocess.run(["docker", "compose", *args], check=True, capture_output=True, timeout=60)


@pytest.mark.skipif(shutil.which("docker") is None, reason="needs the docker command")
def test_task_submitted_while_redis_is_down_is_not_lost(api):
    """Takes about a minute: the sweeper waits that long before publishing a task again."""
    compose("stop", "redis")
    try:
        assert api.get("/health").json()["redis"] == "down"
        task_id = submit(api, BELL)
        assert api.get(f"/tasks/{task_id}").json() == PENDING
    finally:
        compose("start", "redis")

    assert wait_until_done(api, task_id, timeout=90)["status"] == "completed"
