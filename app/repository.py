"""All reads and writes of task state.

Every function runs in its own transaction, and all times use the database clock.
"""

import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import ColumnElement, func, select, update

from app.config import settings
from app.db import SessionLocal
from app.models import Task, TaskStatus

TOO_MANY_ATTEMPTS = "Task could not be completed after several attempts."


def _seconds_from_now(seconds: float) -> ColumnElement:
    return func.now() + timedelta(seconds=seconds)


def create_task(qasm: str) -> uuid.UUID:
    with SessionLocal.begin() as session:
        task = Task(
            qasm=qasm, next_enqueue_at=_seconds_from_now(settings.requeue_after_seconds)
        )
        session.add(task)
        session.flush()
        return task.id


def get_task(task_id: uuid.UUID) -> Task | None:
    with SessionLocal() as session:
        return session.get(Task, task_id)


def claim_task(task_id: uuid.UUID, message_id: str | None = None) -> Task | None:
    """Move pending -> running. Returns None if the task isn't pending.

    Only one of several concurrent callers gets the task, so duplicate messages are harmless.
    """
    with SessionLocal.begin() as session:
        return session.scalar(
            update(Task)
            .where(Task.id == task_id, Task.status == TaskStatus.PENDING)
            .values(
                status=TaskStatus.RUNNING,
                attempts=Task.attempts + 1,
                message_id=message_id,
                lease_expires_at=_seconds_from_now(settings.lease_seconds),
            )
            .returning(Task)
        )


def complete_task(task_id: uuid.UUID, attempt: int, result: dict[str, int]) -> bool:
    return _update_running_task(
        task_id, Task.attempts == attempt, status=TaskStatus.COMPLETED, result=result
    )


def fail_task(task_id: uuid.UUID, attempt: int, error: str) -> bool:
    return _update_running_task(
        task_id, Task.attempts == attempt, status=TaskStatus.FAILED, error=error
    )


def fail_timed_out_task(task_id: uuid.UUID, message_id: str, error: str) -> bool:
    """Like fail_task, for a caller that knows the Celery message but not the attempt number."""
    return _update_running_task(
        task_id, Task.message_id == message_id, status=TaskStatus.FAILED, error=error
    )


def retry_task(task_id: uuid.UUID, attempt: int) -> bool:
    """Send the task back to pending with exponential backoff, or fail it if out of attempts."""
    if attempt >= settings.max_attempts:
        return fail_task(task_id, attempt, TOO_MANY_ATTEMPTS)
    delay = settings.retry_delay_seconds * 2 ** (attempt - 1)
    return _update_running_task(
        task_id,
        Task.attempts == attempt,
        status=TaskStatus.PENDING,
        next_enqueue_at=_seconds_from_now(delay),
    )


def _update_running_task(
    task_id: uuid.UUID, is_current_attempt: ColumnElement[bool], **values
) -> bool:
    """Returns False, changing nothing, if the caller's attempt no longer owns the task."""
    with SessionLocal.begin() as session:
        updated_id = session.scalar(
            update(Task)
            .where(
                Task.id == task_id,
                Task.status == TaskStatus.RUNNING,
                is_current_attempt,
            )
            .values(lease_expires_at=None, **values)
            .returning(Task.id)
        )
        return updated_id is not None


def recover_abandoned_tasks() -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """Handle running tasks whose worker disappeared. Returns (requeued IDs, failed IDs)."""
    expired = (Task.status == TaskStatus.RUNNING, Task.lease_expires_at <= func.now())
    with SessionLocal.begin() as session:
        failed = session.scalars(
            update(Task)
            .where(*expired, Task.attempts >= settings.max_attempts)
            .values(status=TaskStatus.FAILED, error=TOO_MANY_ATTEMPTS, lease_expires_at=None)
            .returning(Task.id)
        ).all()
        requeued = session.scalars(
            update(Task)
            .where(*expired, Task.attempts < settings.max_attempts)
            .values(
                status=TaskStatus.PENDING, next_enqueue_at=func.now(), lease_expires_at=None
            )
            .returning(Task.id)
        ).all()
        return list(requeued), list(failed)


def enqueue_ready_tasks(enqueue: Callable[[uuid.UUID], None], limit: int = 100) -> int:
    """Enqueue ready tasks: those that are pending and whose next_enqueue_at has passed.

    If enqueue raises, they all stay ready for the next call.
    """
    with SessionLocal.begin() as session:
        tasks = session.scalars(
            select(Task)
            .where(Task.status == TaskStatus.PENDING, Task.next_enqueue_at <= func.now())
            .order_by(Task.next_enqueue_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for task in tasks:
            enqueue(task.id)
            task.next_enqueue_at = _seconds_from_now(settings.requeue_after_seconds)
        return len(tasks)
