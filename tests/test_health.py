import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import db, main

client = TestClient(main.app)


@pytest.fixture
def unreachable_services(monkeypatch):
    """Real clients pointed at a closed port, so real connection errors are raised."""
    engine = create_engine("postgresql+psycopg://u:p@127.0.0.1:1/x")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(main, "redis_client", main.create_redis_client("redis://127.0.0.1:1/0"))


def test_health_ok_when_everything_is_up(monkeypatch):
    monkeypatch.setattr(main, "database_is_up", lambda: True)
    monkeypatch.setattr(main, "redis_is_up", lambda: True)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up", "redis": "up"}


def test_health_still_ok_when_only_redis_is_down(monkeypatch, unreachable_services):
    monkeypatch.setattr(main, "database_is_up", lambda: True)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up", "redis": "down"}


def test_health_503_when_database_is_down(unreachable_services):
    started = time.monotonic()
    response = client.get("/health")

    # Must stay well below the 4 s timeout of the container healthcheck.
    assert time.monotonic() - started < 2
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "down", "redis": "down"}
