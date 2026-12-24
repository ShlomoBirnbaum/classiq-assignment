import os

# Set before app modules are imported, so tests can never touch the application database.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://quantum:quantum@localhost:5432/quantum_test"
)

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import OperationalError

from app import db


@pytest.fixture(scope="session")
def migrated_database():
    """Create the test database if needed and build its schema with the real migration."""
    url = make_url(os.environ["DATABASE_URL"])
    assert url.database.endswith("_test"), "Refusing to run tests on a non-test database"

    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            exists = connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
            )
            if not exists:
                connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    except OperationalError as exc:
        pytest.fail(f"These tests need Postgres: run `docker compose up -d postgres`.\n{exc}")
    finally:
        admin.dispose()

    alembic_config = Config("alembic.ini")
    command.upgrade(alembic_config, "head")
    return alembic_config


@pytest.fixture
def database(migrated_database):
    with db.engine.begin() as connection:
        connection.execute(text("TRUNCATE tasks"))
