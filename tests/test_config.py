import pytest
from pydantic import ValidationError

from app.celery_app import celery_app
from app.config import Settings, settings


def test_lease_must_exceed_time_limit():
    """Otherwise a circuit that is still running could be given to a second worker."""
    with pytest.raises(ValidationError, match="lease_seconds must be greater"):
        Settings(time_limit_seconds=120, lease_seconds=120)


def test_celery_enforces_the_time_limit():
    assert celery_app.conf.task_time_limit == settings.time_limit_seconds
