import uuid

from celery import Celery

from app.config import settings

EXECUTE_TASK = "execute_task"

# No result backend: task state and results live only in Postgres.
celery_app = Celery("quantum_tasks", broker=settings.redis_url)
celery_app.conf.update(
    task_ignore_result=True,
    # No soft limit: Aer's compiled code blocks the signal that it relies on.
    task_time_limit=settings.time_limit_seconds,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    # Without a socket timeout, a frozen Redis would block a submission forever.
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
)


def enqueue_task(task_id: uuid.UUID) -> None:
    """Send the task ID to the workers. Raises if Redis is unavailable.

    One immediate retry covers a pooled connection left dead by a Redis restart.
    """
    celery_app.send_task(
        EXECUTE_TASK,
        args=[str(task_id)],
        retry=True,
        retry_policy={"max_retries": 1, "interval_start": 0},
    )
