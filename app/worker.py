import logging
import uuid

from celery import Task as CeleryTask
from celery.exceptions import TimeLimitExceeded
from celery.signals import worker_process_init
from celery.utils.log import get_task_logger

from app import db, repository
from app.celery_app import EXECUTE_TASK, celery_app
from app.quantum import CircuitError, run_circuit

logger = get_task_logger(__name__)
logging.getLogger("qiskit").setLevel(logging.WARNING)  # logs every compiler pass at INFO

TIME_LIMIT_EXCEEDED = "Circuit exceeded the time limit."


@worker_process_init.connect
def use_own_database_connections(**_) -> None:
    """Connections opened by the parent process must not be shared after a fork."""
    db.engine.dispose(close=False)


class CircuitTask(CeleryTask):
    def on_failure(self, exc, celery_id, args, kwargs, einfo) -> None:
        """On a timeout, Celery calls this in the parent and then kills the child process.

        Other errors that reach this point are left for the sweeper to recover.
        """
        if not isinstance(exc, TimeLimitExceeded):
            return
        # If this worker was frozen for a while, another one may already own the task.
        if repository.fail_timed_out_task(uuid.UUID(args[0]), celery_id, TIME_LIMIT_EXCEEDED):
            logger.warning("Task %s exceeded the time limit", args[0])


@celery_app.task(name=EXECUTE_TASK, base=CircuitTask, bind=True)
def execute_task(self, task_id: str) -> None:
    """Run one attempt of a task.

    If the database is lost or the process dies at any point, the exception or crash is
    left alone: the task stays pending or running in Postgres and the sweeper recovers it.
    """
    task = repository.claim_task(uuid.UUID(task_id), self.request.id)
    if task is None:
        logger.info("Task %s is not pending; ignoring duplicate message", task_id)
        return

    logger.info("Task %s started, attempt %d", task_id, task.attempts)
    try:
        counts = run_circuit(task.qasm)
    except CircuitError as exc:
        logger.warning("Task %s failed: %s", task_id, exc)
        saved = repository.fail_task(task.id, task.attempts, str(exc))
    except Exception:
        logger.exception("Task %s hit an unexpected error on attempt %d", task_id, task.attempts)
        saved = repository.retry_task(task.id, task.attempts)
    else:
        saved = repository.complete_task(task.id, task.attempts, counts)
        if saved:
            logger.info("Task %s finished", task_id)

    if not saved:
        logger.warning(
            "Task %s: attempt %d no longer owns this task; result ignored", task_id, task.attempts
        )
