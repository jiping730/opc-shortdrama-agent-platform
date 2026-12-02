"""Add the O1 versioned Script/Evidence contract and event ledger fields."""

from alembic import op
from sqlalchemy import Column, ForeignKey, Integer, String, inspect, text

from agent_platform.db import Base

revision = "0002_o1_contract"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def _columns(bind, table_name: str) -> set[str]:
    return {column["name"] for column in inspect(bind).get_columns(table_name)}


def _add_columns(bind, table_name: str, columns: list[Column]) -> None:
    missing = [column for column in columns if column.name not in _columns(bind, table_name)]
    if not missing:
        return
    with op.batch_alter_table(table_name) as batch:
        for column in missing:
            batch.add_column(column)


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


def _add_unique_index(bind, table_name: str, index_name: str, columns: tuple[str, ...]) -> None:
    if not _has_unique(bind, table_name, columns):
        op.create_index(index_name, table_name, list(columns), unique=True)


def upgrade() -> None:
    bind = op.get_bind()

    # 0001 used metadata.create_all, so this also creates the two new tables on
    # a fresh database. Existing installations receive additive changes below.
    Base.metadata.create_all(bind=bind)

    _add_columns(
        bind,
        "runs",
        [
            Column(
                "script_version_id",
                String(64),
                ForeignKey("script_versions.id", name="fk_runs_script_version"),
                nullable=True,
            )
        ],
    )
    _add_columns(bind, "scenes", [Column("scene_id", String(64), nullable=True)])
    _add_columns(
        bind,
        "step_executions",
        [Column("schema_version", String(50), nullable=True)],
    )
    _add_columns(
        bind,
        "attempts",
        [
            Column(
                "workflow_version_id",
                String(64),
                ForeignKey("workflow_versions.id", name="fk_attempts_workflow_version"),
                nullable=True,
            ),
            Column(
                "script_version_id",
                String(64),
                ForeignKey("script_versions.id", name="fk_attempts_script_version"),
                nullable=True,
            ),
            Column("schema_version", String(50), nullable=True),
        ],
    )
    _add_columns(
        bind,
        "artifacts",
        [
            Column(
                "workflow_version_id",
                String(64),
                ForeignKey("workflow_versions.id", name="fk_artifacts_workflow_version"),
                nullable=True,
            ),
            Column(
                "script_version_id",
                String(64),
                ForeignKey("script_versions.id", name="fk_artifacts_script_version"),
                nullable=True,
            ),
        ],
    )
    _add_columns(
        bind,
        "evidence",
        [
            Column(
                "script_version_id",
                String(64),
                ForeignKey("script_versions.id", name="fk_evidence_script_version"),
                nullable=True,
            ),
            Column("schema_version", String(50), nullable=True),
        ],
    )
    _add_columns(
        bind,
        "review_tasks",
        [
            Column(
                "script_version_id",
                String(64),
                ForeignKey("script_versions.id", name="fk_reviews_script_version"),
                nullable=True,
            ),
            Column("schema_version", String(50), nullable=True),
        ],
    )
    _add_columns(bind, "external_calls", [Column("attempt_no", Integer, nullable=True)])
    _add_columns(
        bind,
        "run_events",
        [
            Column("sequence", Integer, nullable=True),
            Column("schema_version", String(50), nullable=True),
            Column("correlation_id", String(64), nullable=True),
            Column("actor", String(120), nullable=True),
        ],
    )

    # Backfill the additive event fields for databases created by Runtime v1.
    # The new runtime keeps these columns non-null in every new write.
    run_ids = bind.execute(text("SELECT id FROM runs")).scalars().all()
    for run_id in run_ids:
        event_ids = bind.execute(
            text("SELECT id FROM run_events WHERE run_id = :run_id ORDER BY created_at, id"),
            {"run_id": run_id},
        ).scalars()
        for sequence, event_id in enumerate(event_ids, start=1):
            bind.execute(
                text(
                    "UPDATE run_events SET sequence = :sequence, "
                    "correlation_id = (SELECT correlation_id FROM runs WHERE id = :run_id), "
                    "schema_version = COALESCE(schema_version, 'run-event.v1'), "
                    "actor = COALESCE(actor, 'system') WHERE id = :event_id"
                ),
                {"sequence": sequence, "run_id": run_id, "event_id": event_id},
            )

    bind.execute(
        text("UPDATE attempts SET schema_version = COALESCE(schema_version, 'attempt.v1')")
    )
    bind.execute(
        text(
            "UPDATE step_executions SET schema_version = "
            "COALESCE(schema_version, 'step-execution.v1')"
        )
    )
    bind.execute(
        text("UPDATE evidence SET schema_version = COALESCE(schema_version, 'evidence.v1')")
    )
    bind.execute(
        text("UPDATE review_tasks SET schema_version = COALESCE(schema_version, 'review.v1')")
    )
    bind.execute(text("UPDATE external_calls SET attempt_no = COALESCE(attempt_no, 1)"))

    _add_unique_index(
        bind,
        "workflow_versions",
        "uq_workflow_versions_definition_version",
        ("workflow_definition_id", "version"),
    )
    _add_unique_index(bind, "scenes", "uq_scenes_version_id", ("script_version_id", "scene_id"))
    _add_unique_index(
        bind, "step_executions", "uq_step_executions_run_name", ("run_id", "step_name")
    )
    _add_unique_index(bind, "attempts", "uq_attempts_step_number", ("step_id", "attempt_no"))
    _add_unique_index(
        bind,
        "artifacts",
        "uq_artifacts_content_identity",
        ("run_id", "artifact_type", "content_hash", "schema_version"),
    )
    _add_unique_index(
        bind,
        "run_events",
        "uq_run_events_sequence",
        ("run_id", "sequence"),
    )


def downgrade() -> None:
    # The migration is additive and 0001 owns the original tables. Keeping
    # downgrade conservative avoids deleting run history or user artifacts.
    pass
