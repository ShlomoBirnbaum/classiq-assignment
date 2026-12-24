import logging
import uuid

import redis
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app import db, repository
from app.celery_app import enqueue_task
from app.config import settings
from app.models import TaskStatus
from app.schemas import TaskRequest, TaskSubmitted

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Quantum Circuit Execution API")


def create_redis_client(url: str) -> redis.Redis:
    # Fail fast: the default retries would make /health take seconds during an outage.
    return redis.Redis.from_url(
        url,
        socket_connect_timeout=2,
        socket_timeout=2,
        retry=Retry(NoBackoff(), 0),
    )


redis_client = create_redis_client(settings.redis_url)


def database_is_up() -> bool:
    try:
        db.ping()
        return True
    except SQLAlchemyError as exc:
        logger.warning("Database health check failed: %s", exc)
        return False


def redis_is_up() -> bool:
    try:
        redis_client.ping()
        return True
    except redis.RedisError as exc:
        logger.warning("Redis health check failed: %s", exc)
        return False


@app.get("/health")
def health() -> JSONResponse:
    """Only the database decides the status code: tasks are accepted without Redis."""
    database_up = database_is_up()
    return JSONResponse(
        status_code=200 if database_up else 503,
        content={
            "status": "ok" if database_up else "error",
            "database": "up" if database_up else "down",
            "redis": "up" if redis_is_up() else "down",
        },
    )


def error_response(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code, content={"status": "error", "message": message}
    )


@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
@app.exception_handler(PoolTimeoutError)
def database_unavailable(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("Database unavailable during %s %s: %s", request.method, request.url.path, exc)
    return error_response(503, "Service temporarily unavailable.")


@app.exception_handler(RequestValidationError)
def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's usual 422 body, without echoing the submitted input back."""
    detail = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.post("/tasks", status_code=202)
def submit_task(request: TaskRequest) -> TaskSubmitted:
    task_id = repository.create_task(request.qc)
    # The task is committed, so it is accepted from here on, whatever happens to Redis.
    try:
        enqueue_task(task_id)
        logger.info("Task %s submitted", task_id)
    except Exception as exc:
        logger.warning("Task %s saved but not enqueued; the sweeper will do it: %s", task_id, exc)
    return TaskSubmitted(task_id=str(task_id), message="Task submitted successfully.")


@app.get("/tasks/{task_id}")
def read_task(task_id: str) -> JSONResponse:
    try:
        task = repository.get_task(uuid.UUID(task_id))
    except ValueError:  # Not a UUID, so it can't be one of our IDs
        task = None

    if task is None:
        return error_response(404, "Task not found.")
    if task.status == TaskStatus.COMPLETED:
        return JSONResponse({"status": "completed", "result": task.result})
    if task.status == TaskStatus.FAILED:
        return JSONResponse({"status": "failed", "message": task.error})
    return JSONResponse({"status": "pending", "message": "Task is still in progress."})
