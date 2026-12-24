import uuid

from celery.exceptions import SoftTimeLimitExceeded
from celery.utils.log import get_task_logger

from app import repository
from app.celery_app import EXECUTE_TASK, celery_app
from app.quantum import CircuitError, run_circuit

logger = get_task_logger(__name__)


@celery_app.task(name=EXECUTE_TASK)
def execute_task(task_id: str) -> None:
    """Run one attempt of a task.

    If the database is lost or the process dies at any point, the exception or crash is
    left alone: the task stays pending or running in Postgres and the sweeper recovers it.
    """
    task = repository.claim_task(uuid.UUID(task_id))
    if task is None:
        logger.info("Task %s is not pending; ignoring duplicate message", task_id)
        return

    logger.info("Task %s started, attempt %d", task_id, task.attempts)
    try:
        counts = run_circuit(task.qasm)
    except CircuitError as exc:
        logger.warning("Task %s failed: %s", task_id, exc)
        saved = repository.fail_task(task.id, task.attempts, str(exc))
    except SoftTimeLimitExceeded:
        logger.warning("Task %s exceeded the time limit", task_id)
        saved = repository.fail_task(task.id, task.attempts, "Circuit exceeded the time limit.")
    except Exception:
        logger.exception("Task %s hit an unexpected error on attempt %d", task_id, task.attempts)
        saved = repository.retry_task(task.id, task.attempts)
    else:
        saved = repository.complete_task(task.id, task.attempts, counts)
        logger.info("Task %s finished", task_id)

    if not saved:
        logger.warning("Task %s: attempt %d was superseded", task_id, task.attempts)
