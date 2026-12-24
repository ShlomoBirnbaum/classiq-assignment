from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from environment variables; the defaults suit local development."""

    database_url: str = "postgresql+psycopg://quantum:quantum@localhost:5432/quantum"
    redis_url: str = "redis://localhost:6379/0"
    log_level: str = "INFO"

    sweep_interval_seconds: int = 5
    # A pending task not picked up within this time is enqueued again.
    requeue_after_seconds: int = 60
    # A circuit running longer than this is killed and its task fails.
    time_limit_seconds: int = 120
    # A running task is considered abandoned after this time. It must exceed the time limit.
    lease_seconds: int = 180
    max_attempts: int = 3
    # Delay before the first retry; it doubles for each one after that.
    retry_delay_seconds: int = 5
    simulator_max_memory_mb: int = 1024

    @model_validator(mode="after")
    def check_lease(self) -> Self:
        if self.lease_seconds <= self.time_limit_seconds:
            raise ValueError("lease_seconds must be greater than time_limit_seconds")
        return self


settings = Settings()
