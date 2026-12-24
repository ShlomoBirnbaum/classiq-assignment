"""Recovers tasks that lost their queue message or their worker.

It decides only from Postgres and keeps no state, so it can be restarted at any time.
"""

import logging
import signal
import threading

from app import repository
from app.celery_app import publish_task
from app.config import settings

logger = logging.getLogger(__name__)


def sweep() -> None:
    requeued, failed = repository.recover_expired_tasks()
    for task_id in requeued:
        logger.warning("Task %s lost its worker; requeued", task_id)
    for task_id in failed:
        logger.error("Task %s lost its worker and has no attempts left; failed", task_id)

    # Each batch published stops being ready, so this ends once the backlog is cleared.
    while count := repository.dispatch_ready_tasks(publish_task):
        logger.info("Published %d ready tasks", count)


def run(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            sweep()
        except Exception as exc:  # e.g. Postgres or Redis is down: try again next time
            logger.error("Sweep failed: %s", exc)
        stop.wait(settings.sweep_interval_seconds)


if __name__ == "__main__":
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    logger.info("Sweeper started, interval %d s", settings.sweep_interval_seconds)
    run(stop_event)
