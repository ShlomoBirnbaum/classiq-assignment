from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.config import settings

# A new connection for every transaction costs about 20 ms, but it always has a timeout.
# A pooled connection to a frozen Postgres would hang, and pools can't be shared across forks.
engine = create_engine(
    settings.database_url,
    poolclass=NullPool,
    connect_args={"connect_timeout": 3},
)

# Returned objects stay readable after their transaction ends.
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def ping() -> None:
    """Raise if the database is unreachable."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
