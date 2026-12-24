from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from environment variables; the defaults suit local development."""

    database_url: str = "postgresql+psycopg://quantum:quantum@localhost:5432/quantum"
    redis_url: str = "redis://localhost:6379/0"
    log_level: str = "INFO"


settings = Settings()
