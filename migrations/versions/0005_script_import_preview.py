"""Persist the O2 script import preview and confirmation boundary."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0005_script_import_preview"
down_revision = "0004_o1_reliability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "import_previews" in inspect(bind).get_table_names():
        return
    op.create_table(
        "import_previews",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("project_id", sa.String(length=64), nullable=False),
        sa.Column("script_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("parser_version", sa.String(length=80), nullable=False),
        sa.Column("scenes_json", sa.JSON(), nullable=False),
        sa.Column("validation_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("confirmed_script_version_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["confirmed_script_version_id"], ["script_versions.id"]),
    )
    op.create_index("ix_import_previews_project_id", "import_previews", ["project_id"])
    op.create_index("ix_import_previews_script_id", "import_previews", ["script_id"])
    op.create_index("ix_import_previews_content_hash", "import_previews", ["content_hash"])
    op.create_index("ix_import_previews_status", "import_previews", ["status"])
    op.create_index(
        "ix_import_previews_confirmed_script_version_id",
        "import_previews",
        ["confirmed_script_version_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if "import_previews" not in inspect(bind).get_table_names():
        return
    op.drop_index("ix_import_previews_confirmed_script_version_id", table_name="import_previews")
    op.drop_index("ix_import_previews_status", table_name="import_previews")
    op.drop_index("ix_import_previews_content_hash", table_name="import_previews")
    op.drop_index("ix_import_previews_script_id", table_name="import_previews")
    op.drop_index("ix_import_previews_project_id", table_name="import_previews")
    op.drop_table("import_previews")
