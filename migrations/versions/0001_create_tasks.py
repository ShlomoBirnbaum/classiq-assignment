"""Create the tasks table."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("qasm", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("error", sa.Text()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_dispatch_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')", name="tasks_status_valid"
        ),
        sa.CheckConstraint(
            "status <> 'completed' OR result IS NOT NULL", name="tasks_completed_has_result"
        ),
        sa.CheckConstraint("status <> 'failed' OR error IS NOT NULL", name="tasks_failed_has_error"),
    )
    op.create_index(
        "tasks_pending_dispatch_idx",
        "tasks",
        ["next_dispatch_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "tasks_running_lease_idx",
        "tasks",
        ["lease_expires_at"],
        postgresql_where=sa.text("status = 'running'"),
    )


def downgrade() -> None:
    op.drop_table("tasks")
