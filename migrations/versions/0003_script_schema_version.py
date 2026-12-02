"""Add the ScriptVersion schema contract marker."""

from alembic import op
from sqlalchemy import Column, String, inspect, text

revision = "0003_script_schema_version"
down_revision = "0002_o1_contract"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "schema_version" not in {
        column["name"] for column in inspect(bind).get_columns("script_versions")
    }:
        with op.batch_alter_table("script_versions") as batch:
            batch.add_column(Column("schema_version", String(50), nullable=True))
    bind.execute(
        text("UPDATE script_versions SET schema_version = COALESCE(schema_version, 'script.v1')")
    )


def downgrade() -> None:
    # Keep historical script records intact; this marker is harmless if an
    # installation rolls back the application code before a later migration.
    pass
