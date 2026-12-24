import uuid

import pytest
from celery.exceptions import TimeLimitExceeded
from sqlalchemy import text

from app import db, repository, worker
from app.config import settings
from app.models import TaskStatus
from app.quantum import CircuitError

pytestmark = pytest.mark.usefixtures("database")


@pytest.fixture
def circuit(monkeypatch):
    """Replace the simulation with one that returns or raises a given outcome."""
    calls = []

    def set_outcome(outcome):
        def fake_run(qasm):
            calls.append(qasm)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(worker, "run_circuit", fake_run)
        return calls

    return set_outcome


def execute(task_id: uuid.UUID):
    worker.execute_task(str(task_id))
    return repository.get_task(task_id)


def test_real_circuit_is_completed():
    task = execute(
        repository.create_task("OPENQASM 3.0; qubit q; bit c; c = measure q;")
    )

    assert (task.status, task.result) == (TaskStatus.COMPLETED, {"0": 1024})


def test_duplicate_message_runs_circuit_once(circuit):
    calls = circuit({"0": 1024})
    task_id = repository.create_task("qasm")

    execute(task_id)
    task = execute(task_id)

    assert calls == ["qasm"]
    assert (task.status, task.attempts) == (TaskStatus.COMPLETED, 1)


def test_circuit_error_is_not_retried(circuit):
    circuit(CircuitError("Invalid QASM3: oops"))

    task = execute(repository.create_task("qasm"))

    assert (task.status, task.error, task.attempts) == (
        TaskStatus.FAILED,
        "Invalid QASM3: oops",
        1,
    )


def report_failure(task_id: uuid.UUID, message_id: str, error: Exception):
    """Call the hook the way Celery does when an attempt ends with an error."""
    worker.execute_task.on_failure(error, message_id, [str(task_id)], {}, None)
    return repository.get_task(task_id)


def test_worker_records_which_message_it_is_running(circuit):
    circuit({"0": 1024})
    task_id = repository.create_task("qasm")

    worker.execute_task.apply(args=[str(task_id)], task_id="message-1")

    assert repository.get_task(task_id).message_id == "message-1"


def test_timeout_fails_the_running_task():
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id, "message-1")

    task = report_failure(task_id, "message-1", TimeLimitExceeded(120))

    assert (task.status, task.error) == (TaskStatus.FAILED, worker.TIME_LIMIT_EXCEEDED)


def test_late_timeout_does_not_fail_a_newer_attempt():
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id, "message-1")
    repository.retry_task(task_id, 1)
    repository.claim_task(task_id, "message-2")

    task = report_failure(task_id, "message-1", TimeLimitExceeded(120))

    assert (task.status, task.attempts) == (TaskStatus.RUNNING, 2)


def test_timeout_does_not_change_a_finished_task():
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id, "message-1")
    repository.complete_task(task_id, 1, {"0": 1024})

    task = report_failure(task_id, "message-1", TimeLimitExceeded(120))

    assert task.status == TaskStatus.COMPLETED


def test_other_errors_are_left_for_recovery():
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id, "message-1")

    task = report_failure(task_id, "message-1", ConnectionError("db"))

    assert task.status == TaskStatus.RUNNING


def test_unexpected_error_is_retried_until_it_succeeds(circuit):
    circuit(RuntimeError("internal detail"))
    task_id = repository.create_task("qasm")
    assert execute(task_id).status == TaskStatus.PENDING

    circuit({"0": 1024})
    task = execute(task_id)

    assert (task.status, task.attempts) == (TaskStatus.COMPLETED, 2)


def test_repeated_unexpected_error_fails_without_leaking_details(circuit):
    circuit(RuntimeError("internal detail"))
    task_id = repository.create_task("qasm")

    for _ in range(settings.max_attempts):
        task = execute(task_id)

    assert (task.status, task.error) == (TaskStatus.FAILED, repository.TOO_MANY_ATTEMPTS)


def test_result_of_an_abandoned_attempt_is_ignored(monkeypatch, caplog):
    task_id = repository.create_task("qasm")

    def slow_run(_):
        """While this attempt runs, its lease expires and another worker takes the task."""
        with db.engine.begin() as connection:
            connection.execute(text("UPDATE tasks SET lease_expires_at = now()"))
        repository.recover_abandoned_tasks()
        repository.claim_task(task_id)
        return {"0": 1024}

    monkeypatch.setattr(worker, "run_circuit", slow_run)
    caplog.set_level("INFO")

    task = execute(task_id)

    assert (task.status, task.result, task.attempts) == (TaskStatus.RUNNING, None, 2)
    assert "attempt 1 no longer owns this task" in caplog.text
    assert "finished" not in caplog.text
