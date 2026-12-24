import logging

import redis
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.config import settings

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
