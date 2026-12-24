"""Rename tasks.next_dispatch_at to next_enqueue_at."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.alter_column("tasks", "next_dispatch_at", new_column_name="next_enqueue_at")
    op.execute("ALTER INDEX tasks_pending_dispatch_idx RENAME TO tasks_pending_enqueue_idx")


def downgrade() -> None:
    op.execute("ALTER INDEX tasks_pending_enqueue_idx RENAME TO tasks_pending_dispatch_idx")
    op.alter_column("tasks", "next_enqueue_at", new_column_name="next_dispatch_at")
