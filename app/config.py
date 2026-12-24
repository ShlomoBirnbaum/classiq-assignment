from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from environment variables; the defaults suit local development."""

    database_url: str = "postgresql+psycopg://quantum:quantum@localhost:5432/quantum"
    redis_url: str = "redis://localhost:6379/0"
    log_level: str = "INFO"

    # A pending task not picked up within this time is published again.
    dispatch_timeout_seconds: int = 60
    # Soft limit: the task fails cleanly. Hard limit: the process running it is killed.
    soft_time_limit_seconds: int = 100
    hard_time_limit_seconds: int = 120
    # A running task is considered abandoned after this time. Keep it above the hard limit.
    lease_seconds: int = 180
    max_attempts: int = 3
    retry_backoff_seconds: int = 5
    simulator_max_memory_mb: int = 1024


settings = Settings()
