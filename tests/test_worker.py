import uuid

import pytest
from celery.exceptions import SoftTimeLimitExceeded

from app import repository, worker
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


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (CircuitError("Invalid QASM3: oops"), "Invalid QASM3: oops"),
        (SoftTimeLimitExceeded(), "Circuit exceeded the time limit."),
    ],
)
def test_permanent_error_is_not_retried(circuit, error, message):
    circuit(error)

    task = execute(repository.create_task("qasm"))

    assert (task.status, task.error, task.attempts) == (TaskStatus.FAILED, message, 1)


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

    assert (task.status, task.error) == (TaskStatus.FAILED, repository.ATTEMPTS_EXHAUSTED)
