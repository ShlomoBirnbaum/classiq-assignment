import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import db, repository
from app.config import settings
from app.models import TaskStatus

pytestmark = pytest.mark.usefixtures("database")


def run_sql(sql: str, **params) -> None:
    with db.engine.begin() as connection:
        connection.execute(text(sql), params)


def seconds_until(column: str, task_id: uuid.UUID) -> float:
    with db.engine.connect() as connection:
        return connection.scalar(
            text(f"SELECT extract(epoch FROM {column} - now())::float FROM tasks WHERE id = :id"),
            {"id": task_id},
        )


def expire_lease(task_id: uuid.UUID) -> None:
    run_sql("UPDATE tasks SET lease_expires_at = now() - interval '1 s' WHERE id = :id", id=task_id)


def make_ready(task_id: uuid.UUID) -> None:
    run_sql("UPDATE tasks SET next_enqueue_at = now() - interval '1 s' WHERE id = :id", id=task_id)


def test_models_match_migration(migrated_database):
    command.check(migrated_database)


def test_created_task_is_pending():
    task = repository.get_task(repository.create_task("qasm"))

    assert (task.status, task.qasm, task.attempts) == (TaskStatus.PENDING, "qasm", 0)


def test_unknown_task_is_none():
    assert repository.get_task(uuid.uuid4()) is None
    assert repository.claim_task(uuid.uuid4()) is None


def test_claim_marks_running_and_sets_lease():
    task_id = repository.create_task("qasm")

    claimed = repository.claim_task(task_id)

    assert (claimed.status, claimed.qasm, claimed.attempts) == (TaskStatus.RUNNING, "qasm", 1)
    assert seconds_until("lease_expires_at", task_id) == pytest.approx(
        settings.lease_seconds, abs=5
    )


def test_concurrent_claims_have_one_winner():
    task_id = repository.create_task("qasm")

    with ThreadPoolExecutor(max_workers=8) as pool:
        claims = list(pool.map(repository.claim_task, [task_id] * 8))

    assert sum(claim is not None for claim in claims) == 1
    assert repository.get_task(task_id).attempts == 1


def test_complete_stores_result():
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id)

    assert repository.complete_task(task_id, 1, {"0": 1024})

    task = repository.get_task(task_id)
    assert (task.status, task.result) == (TaskStatus.COMPLETED, {"0": 1024})
    assert task.lease_expires_at is None


def test_finished_task_cannot_change():
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id)
    repository.fail_task(task_id, 1, "bad circuit")

    assert not repository.complete_task(task_id, 1, {"0": 1024})
    assert repository.claim_task(task_id) is None

    task = repository.get_task(task_id)
    assert (task.status, task.error, task.result) == (TaskStatus.FAILED, "bad circuit", None)


def test_stale_attempt_cannot_overwrite_newer_one():
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id)
    expire_lease(task_id)
    repository.recover_abandoned_tasks()
    assert repository.claim_task(task_id).attempts == 2

    assert not repository.complete_task(task_id, 1, {"stale": 1})
    assert not repository.fail_task(task_id, 1, "stale")
    assert not repository.retry_task(task_id, 1)
    assert repository.complete_task(task_id, 2, {"fresh": 1})

    assert repository.get_task(task_id).result == {"fresh": 1}


def test_retry_backs_off_then_fails():
    task_id = repository.create_task("qasm")

    for attempt in range(1, settings.max_attempts):
        repository.claim_task(task_id)
        assert repository.retry_task(task_id, attempt)
        assert repository.get_task(task_id).status == TaskStatus.PENDING
        assert seconds_until("next_enqueue_at", task_id) == pytest.approx(
            settings.retry_delay_seconds * 2 ** (attempt - 1), abs=2
        )

    repository.claim_task(task_id)
    assert repository.retry_task(task_id, settings.max_attempts)

    task = repository.get_task(task_id)
    assert (task.status, task.error) == (TaskStatus.FAILED, repository.TOO_MANY_ATTEMPTS)


def test_expired_lease_is_requeued_then_failed():
    task_id = repository.create_task("qasm")

    for _ in range(settings.max_attempts - 1):
        repository.claim_task(task_id)
        expire_lease(task_id)
        assert repository.recover_abandoned_tasks() == ([task_id], [])
        assert repository.get_task(task_id).status == TaskStatus.PENDING

    repository.claim_task(task_id)
    expire_lease(task_id)
    assert repository.recover_abandoned_tasks() == ([], [task_id])
    assert repository.get_task(task_id).error == repository.TOO_MANY_ATTEMPTS


def test_live_lease_is_left_alone():
    task_id = repository.create_task("qasm")
    repository.claim_task(task_id)

    assert repository.recover_abandoned_tasks() == ([], [])
    assert repository.get_task(task_id).status == TaskStatus.RUNNING


def test_only_ready_tasks_are_enqueued():
    ready, running = repository.create_task("ready"), repository.create_task("running")
    repository.create_task("not ready yet")
    make_ready(ready)
    make_ready(running)
    repository.claim_task(running)
    enqueued = []

    assert repository.enqueue_ready_tasks(enqueued.append) == 1
    assert enqueued == [ready]
    # Just enqueued, so it is no longer ready.
    assert repository.enqueue_ready_tasks(enqueued.append) == 0


def test_new_task_becomes_ready_after_the_requeue_delay():
    task_id = repository.create_task("qasm")

    assert seconds_until("next_enqueue_at", task_id) == pytest.approx(
        settings.requeue_after_seconds, abs=5
    )


def test_two_sweepers_do_not_enqueue_the_same_task():
    task_id = repository.create_task("qasm")
    make_ready(task_id)
    enqueued = []

    def enqueue_while_another_sweeper_runs(ready_id):
        assert repository.enqueue_ready_tasks(enqueued.append) == 0
        enqueued.append(ready_id)

    repository.enqueue_ready_tasks(enqueue_while_another_sweeper_runs)

    assert enqueued == [task_id]


def test_failed_enqueue_leaves_task_ready():
    task_id = repository.create_task("qasm")
    make_ready(task_id)

    def broken_enqueue(_):
        raise ConnectionError("redis is down")

    with pytest.raises(ConnectionError):
        repository.enqueue_ready_tasks(broken_enqueue)

    enqueued = []
    repository.enqueue_ready_tasks(enqueued.append)
    assert enqueued == [task_id]


@pytest.mark.parametrize("status", ["completed", "failed", "nonsense"])
def test_database_rejects_inconsistent_states(status):
    task_id = repository.create_task("qasm")

    with pytest.raises(IntegrityError):
        run_sql("UPDATE tasks SET status = :status WHERE id = :id", status=status, id=task_id)
