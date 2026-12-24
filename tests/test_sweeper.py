import threading

import pytest
from sqlalchemy import text

from app import db, repository, sweeper
from app.config import settings
from app.models import TaskStatus


@pytest.fixture
def enqueued(monkeypatch):
    task_ids = []
    monkeypatch.setattr(sweeper, "enqueue_task", task_ids.append)
    return task_ids


def set_in_past(column: str) -> None:
    with db.engine.begin() as connection:
        connection.execute(text(f"UPDATE tasks SET {column} = now() - interval '1 s'"))


def test_ready_task_is_enqueued_once(database, enqueued):
    task_id = repository.create_task("qasm")
    sweeper.sweep()
    assert enqueued == []

    set_in_past("next_enqueue_at")
    sweeper.sweep()
    sweeper.sweep()

    assert enqueued == [task_id]


def test_large_backlog_is_cleared_in_one_sweep(database, enqueued):
    task_ids = {repository.create_task("qasm") for _ in range(101)}  # batch size is 100
    set_in_past("next_enqueue_at")

    sweeper.sweep()

    assert len(enqueued) == 101
    assert set(enqueued) == task_ids


def test_failed_enqueue_is_retried_by_next_sweep(database, monkeypatch):
    task_id = repository.create_task("qasm")
    set_in_past("next_enqueue_at")

    def broken_enqueue(_):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(sweeper, "enqueue_task", broken_enqueue)
    with pytest.raises(ConnectionError):
        sweeper.sweep()

    enqueued = []
    monkeypatch.setattr(sweeper, "enqueue_task", enqueued.append)
    sweeper.sweep()
    assert enqueued == [task_id]


def test_task_of_a_dead_worker_is_enqueued_again(database, enqueued):
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id)
    set_in_past("lease_expires_at")

    sweeper.sweep()

    assert enqueued == [task_id]
    assert repository.get_task(task_id).status == TaskStatus.PENDING


def test_loop_survives_a_failed_sweep(monkeypatch):
    monkeypatch.setattr(settings, "sweep_interval_seconds", 0)
    stop = threading.Event()
    calls = []

    def flaky_sweep():
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("postgres is down")
        stop.set()

    monkeypatch.setattr(sweeper, "sweep", flaky_sweep)

    sweeper.run(stop)

    assert len(calls) == 2
