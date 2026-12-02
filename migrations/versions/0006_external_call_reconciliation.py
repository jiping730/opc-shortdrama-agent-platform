"""Add provider receipt fields for ExternalCall reconciliation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0006_external_call_recon"
down_revision = "0005_script_import_preview"
branch_labels = None
depends_on = None


_COLUMNS = (
    ("provider_request_id", sa.String(length=200), True),
    ("session_id", sa.String(length=200), True),
    ("nonce", sa.String(length=200), True),
    ("generation", sa.Integer(), False),
    ("correlation_id", sa.String(length=64), True),
)


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("external_calls")}
    for name, column_type, nullable in _COLUMNS:
        if name not in columns:
            op.add_column(
                "external_calls",
                sa.Column(
                    name,
                    column_type,
                    nullable=nullable,
                    server_default="1" if name == "generation" else None,
                ),
            )
    for name, _, _ in _COLUMNS:
        index_name = f"ix_external_calls_{name}"
        if index_name not in {item["name"] for item in inspect(bind).get_indexes("external_calls")}:
            op.create_index(index_name, "external_calls", [name])


def downgrade() -> None:
    bind = op.get_bind()
    indexes = {item["name"] for item in inspect(bind).get_indexes("external_calls")}
    for name, _, _ in reversed(_COLUMNS):
        index_name = f"ix_external_calls_{name}"
        if index_name in indexes:
            op.drop_index(index_name, table_name="external_calls")
        columns = {column["name"] for column in inspect(bind).get_columns("external_calls")}
        if name in columns:
            op.drop_column("external_calls", name)
