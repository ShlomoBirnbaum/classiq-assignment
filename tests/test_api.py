import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select

from app import db, main, repository
from app.models import Task, TaskStatus
from app.schemas import MAX_QASM_LENGTH

client = TestClient(main.app)

PENDING = {"status": "pending", "message": "Task is still in progress."}
NOT_FOUND = {"status": "error", "message": "Task not found."}
UNAVAILABLE = {"status": "error", "message": "Service temporarily unavailable."}


@pytest.fixture
def published(monkeypatch):
    """Capture published task IDs instead of sending them to Redis."""
    task_ids = []
    monkeypatch.setattr(main, "publish_task", task_ids.append)
    return task_ids


@pytest.fixture
def database_down(monkeypatch):
    engine = create_engine("postgresql+psycopg://u:p@127.0.0.1:1/x")
    db.SessionLocal.configure(bind=engine)
    yield
    db.SessionLocal.configure(bind=db.engine)


def count_tasks() -> int:
    with db.SessionLocal() as session:
        return session.scalar(select(func.count()).select_from(Task))


def test_submit_saves_and_publishes_task(database, published):
    response = client.post("/tasks", json={"qc": "OPENQASM 3.0;"})

    assert response.status_code == 202
    task_id = uuid.UUID(response.json()["task_id"])
    assert response.json() == {
        "task_id": str(task_id),
        "message": "Task submitted successfully.",
    }
    assert published == [task_id]
    assert repository.get_task(task_id).qasm == "OPENQASM 3.0;"


def test_task_is_committed_before_it_is_published(database, monkeypatch):
    seen = []
    monkeypatch.setattr(main, "publish_task", lambda id_: seen.append(repository.get_task(id_)))

    client.post("/tasks", json={"qc": "qasm"})

    assert seen[0].status == TaskStatus.PENDING


def test_submit_succeeds_when_publish_fails(database, monkeypatch):
    def broken_publish(_):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(main, "publish_task", broken_publish)

    response = client.post("/tasks", json={"qc": "qasm"})

    assert response.status_code == 202
    assert client.get(f"/tasks/{response.json()['task_id']}").json() == PENDING


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"",
        b"[]",
        b"{}",
        b'{"qc": null}',
        b'{"qc": 123}',
        b'{"qc": ""}',
        b'{"qc": " \\n "}',
        b'{"qc": "a\\u0000b"}',
        b'{"qc": "a\\ud800b"}',
        b'{"qc": "' + b"x" * (MAX_QASM_LENGTH + 1) + b'"}',
    ],
    ids=["not-json", "empty", "list", "missing", "null", "number", "empty-qc", "blank", "nul",
         "lone-surrogate", "too-long"],
)
def test_malformed_request_is_rejected(database, published, body):
    response = client.post("/tasks", content=body, headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"]
    assert len(response.content) < 1000  # the input isn't echoed back
    assert count_tasks() == 0
    assert published == []


def test_get_pending_and_running(database):
    task_id = repository.create_task("qasm")
    assert client.get(f"/tasks/{task_id}").json() == PENDING

    repository.claim_task(task_id)
    response = client.get(f"/tasks/{task_id}")
    assert (response.status_code, response.json()) == (200, PENDING)


def test_get_completed(database):
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id)
    repository.complete_task(task_id, 1, {"0": 512, "1": 512})

    response = client.get(f"/tasks/{task_id}")

    assert response.status_code == 200
    assert response.json() == {"status": "completed", "result": {"0": 512, "1": 512}}


def test_get_failed(database):
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id)
    repository.fail_task(task_id, 1, "Invalid QASM3: oops")

    response = client.get(f"/tasks/{task_id}")

    assert response.status_code == 200
    assert response.json() == {"status": "failed", "message": "Invalid QASM3: oops"}


@pytest.mark.parametrize("task_id", [str(uuid.uuid4()), "12345"])
def test_get_unknown_task(database, task_id):
    response = client.get(f"/tasks/{task_id}")

    assert (response.status_code, response.json()) == (404, NOT_FOUND)


def test_database_down_returns_503(database_down, published):
    for response in (
        client.post("/tasks", json={"qc": "qasm"}),
        client.get(f"/tasks/{uuid.uuid4()}"),
    ):
        assert (response.status_code, response.json()) == (503, UNAVAILABLE)
    assert published == []
