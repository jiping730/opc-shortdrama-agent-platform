"""Add durable task lease and fencing fields for the production queue boundary."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0008_o5_task_leases"
down_revision = "0007_o5_outbox"
branch_labels = None
depends_on = None


_COLUMNS = (
    ("attempts", sa.Integer(), False, "0"),
    ("last_error", sa.Text(), True, None),
    ("lease_owner", sa.String(length=120), True, None),
    ("lease_until", sa.DateTime(timezone=True), True, None),
    ("fencing_token", sa.Integer(), False, "0"),
    ("retry_at", sa.DateTime(timezone=True), True, None),
    ("dead_letter", sa.Boolean(), False, "0"),
    ("idempotency_key", sa.String(length=200), True, None),
)


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("tasks")}
    for name, column_type, nullable, default in _COLUMNS:
        if name not in columns:
            op.add_column(
                "tasks",
                sa.Column(
                    name,
                    column_type,
                    nullable=nullable,
                    server_default=default,
                ),
            )
    indexes = {item["name"] for item in inspect(bind).get_indexes("tasks")}
    if "ix_tasks_idempotency_key" not in indexes:
        op.create_index("ix_tasks_idempotency_key", "tasks", ["idempotency_key"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    indexes = {item["name"] for item in inspect(bind).get_indexes("tasks")}
    if "ix_tasks_idempotency_key" in indexes:
        op.drop_index("ix_tasks_idempotency_key", table_name="tasks")
    columns = {column["name"] for column in inspect(bind).get_columns("tasks")}
    for name, _, _, _ in reversed(_COLUMNS):
        if name in columns:
            op.drop_column("tasks", name)
