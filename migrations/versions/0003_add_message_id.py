"""Add tasks.message_id, the Celery message that started the current attempt."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.add_column("tasks", sa.Column("message_id", sa.Text()))


def downgrade() -> None:
    op.drop_column("tasks", "message_id")
