import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Index, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class Base(DeclarativeBase):
    pass


class Task(Base):
    """The CHECK constraints on status, result and error live in the migration."""

    __tablename__ = "tasks"
    __table_args__ = (
        Index(
            "tasks_pending_enqueue_idx",
            "next_enqueue_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index(
            "tasks_running_lease_idx",
            "lease_expires_at",
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    qasm: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=TaskStatus.PENDING.value)
    result: Mapped[dict[str, int] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    # Counted at claim time, so attempts that kill the worker are counted too.
    attempts: Mapped[int] = mapped_column(server_default="0")
    # The Celery message that started the current attempt.
    message_id: Mapped[str | None] = mapped_column(Text)
    # A pending task past this time is (re)enqueued by the sweeper.
    next_enqueue_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # A running task past this time is assumed to have lost its worker.
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
