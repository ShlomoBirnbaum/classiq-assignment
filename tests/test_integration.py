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
# Measuring mid-circuit makes the simulator repeat all the work for each of the 1024 shots.
ENTANGLE = "".join(f"cx q[{i}], q[{i + 1}];\n" for i in range(12))
SLOW = HEADER + (
    f"qubit[13] q;\nbit[13] c;\nrx(0.3) q;\n{ENTANGLE}"
    f"c[0] = measure q[0];\nreset q[0];\nh q[0];\n{ENTANGLE}c = measure q;\n"
)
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


def compose(*args: str) -> str:
    command = ["docker", "compose", *args]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=60)
    return result.stdout.strip()


def query(sql: str) -> str:
    psql = 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "$0"'
    return compose("exec", "-T", "postgres", "sh", "-c", psql, sql)


needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker")


@needs_docker
def test_circuit_of_a_killed_worker_runs_again(api):
    task_id = submit(api, SLOW)
    status = f"SELECT status FROM tasks WHERE id = '{task_id}'"
    deadline = time.monotonic() + 15
    while query(status) != "running":
        assert time.monotonic() < deadline, "the worker never started the circuit"

    compose("kill", "worker")
    try:
        assert query(status) == "running"  # it was killed before it could finish
        # Skip the rest of the 3-minute lease instead of waiting for it.
        query(f"UPDATE tasks SET lease_expires_at = now() WHERE id = '{task_id}'")
    finally:
        compose("start", "worker")

    assert wait_until_done(api, task_id, timeout=90)["status"] == "completed"
    assert query(f"SELECT attempts FROM tasks WHERE id = '{task_id}'") == "2"


@needs_docker
def test_task_submitted_while_redis_is_down_is_not_lost(api):
    """Takes about a minute: the sweeper waits that long before enqueueing a task again."""
    compose("stop", "redis")
    try:
        assert api.get("/health").json()["redis"] == "down"
        task_id = submit(api, BELL)
        assert api.get(f"/tasks/{task_id}").json() == PENDING
    finally:
        compose("start", "redis")

    assert wait_until_done(api, task_id, timeout=90)["status"] == "completed"
