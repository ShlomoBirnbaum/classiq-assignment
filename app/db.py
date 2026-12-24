from sqlalchemy import create_engine, text

from app.config import settings

# pool_pre_ping replaces connections that died in a Postgres restart.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 3},
)


def ping() -> None:
    """Raise if the database is unreachable."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
