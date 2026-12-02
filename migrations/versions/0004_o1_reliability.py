"""Harden O1 idempotency keys for attempts and external calls."""

from alembic import op
from sqlalchemy import inspect

revision = "0004_o1_reliability"
down_revision = "0003_script_schema_version"
branch_labels = None
depends_on = None


def _has_unique(bind, table_name: str, columns: tuple[str, ...]) -> bool:
    inspector = inspect(bind)
    target = set(columns)
    for constraint in inspector.get_unique_constraints(table_name):
        if set(constraint.get("column_names") or []) == target:
            return True
    for index in inspector.get_indexes(table_name):
        if index.get("unique") and set(index.get("column_names") or []) == target:
            return True
    return False


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_unique(bind, "attempts", ("idempotency_key",)):
        op.create_index("uq_attempts_idempotency_key", "attempts", ["idempotency_key"], unique=True)
    if not _has_unique(bind, "external_calls", ("idempotency_key",)):
        op.create_index(
            "uq_external_calls_idempotency_key",
            "external_calls",
            ["idempotency_key"],
            unique=True,
        )


def downgrade() -> None:
    # Keep historical idempotency records intact when application code rolls
    # back; the unique indexes can be removed deliberately in a later migration.
    pass
