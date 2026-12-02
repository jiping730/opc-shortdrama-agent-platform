from __future__ import annotations

import time
from typing import Any, Iterable

from sqlalchemy import desc, func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from .db import (
    ArtifactModel,
    AttemptModel,
    CheckpointModel,
    Database,
    EvidenceModel,
    ExternalCallModel,
    ImportPreviewModel,
    OutboxEventModel,
    ProjectModel,
    ReviewTaskModel,
    RunEventModel,
    RunModel,
    SceneModel,
    ScriptVersionModel,
    StepExecutionModel,
    TaskModel,
    ToolCallModel,
    WorkflowDefinitionModel,
    WorkflowVersionModel,
    WorkspaceModel,
)
from .domain import (
    ArtifactConflict,
    ContractViolation,
    ExternalCallStatus,
    assert_external_call_transition,
    content_hash,
    stable_id,
    utcnow,
)
from .schemas import validate_source_range


class Repository:
    def __init__(self, database: Database) -> None:
        self.db = database

    def ensure_defaults(
        self,
        workflow_steps: list[str],
        *,
        workflow_name: str = "script-to-storyboard",
        workflow_version: str = "1.0.0",
        workflow_description: str = "Deterministic, evidence-backed script to storyboard workflow",
        definition_id: str | None = None,
        version_id: str | None = None,
    ) -> WorkflowVersionModel:
        """Ensure the registered workflow definition/version exists.

        The default values preserve the original storyboard identifiers. Named
        adapters receive deterministic identifiers so the runtime can persist an
        injected workflow without coupling the repository to one business plugin.
        """
        with self.db.session() as session:
            workspace = session.get(WorkspaceModel, "default-workspace")
            if workspace is None:
                session.add(WorkspaceModel(id="default-workspace", name="Default Workspace"))
            definition = session.execute(
                select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.name == workflow_name)
            ).scalar_one_or_none()
            if definition is None:
                definition = WorkflowDefinitionModel(
                    id=definition_id
                    or (
                        "workflow_script_to_storyboard"
                        if workflow_name == "script-to-storyboard"
                        else stable_id("workflow", workflow_name)
                    ),
                    name=workflow_name,
                    description=workflow_description,
                )
                session.add(definition)
                session.flush()
            version = session.execute(
                select(WorkflowVersionModel).where(
                    WorkflowVersionModel.workflow_definition_id == definition.id,
                    WorkflowVersionModel.version == workflow_version,
                )
            ).scalar_one_or_none()
            if version is None:
                version = WorkflowVersionModel(
                    id=version_id
                    or (
                        "workflow_script_to_storyboard_v1"
                        if workflow_name == "script-to-storyboard" and workflow_version == "1.0.0"
                        else stable_id("workflow-version", workflow_name, workflow_version)
                    ),
                    workflow_definition_id=definition.id,
                    version=workflow_version,
                    step_names=workflow_steps,
                    is_active=True,
                )
                session.add(version)
            return version

    def ensure_project(
        self, project_id: str, workspace_id: str, name: str | None = None
    ) -> ProjectModel:
        with self.db.session() as session:
            workspace = session.get(WorkspaceModel, workspace_id)
            if workspace is None:
                session.add(WorkspaceModel(id=workspace_id, name=workspace_id))
            project = session.get(ProjectModel, project_id)
            if project is None:
                project = ProjectModel(
                    id=project_id,
                    workspace_id=workspace_id,
                    name=name or project_id,
                )
                session.add(project)
            return project

    def get_project(self, project_id: str) -> ProjectModel | None:
        with self.db.session() as session:
            return session.get(ProjectModel, project_id)

    def list_projects(self, *, workspace_id: str | None = None) -> list[ProjectModel]:
        with self.db.session() as session:
            stmt = select(ProjectModel).order_by(ProjectModel.created_at)
            if workspace_id:
                stmt = stmt.where(ProjectModel.workspace_id == workspace_id)
            return list(session.execute(stmt).scalars())

    def create_script_version(
        self,
        *,
        script_version_id: str,
        project_id: str,
        script_id: str,
        title: str,
        content: str,
        parser_version: str,
        schema_version: str = "script.v1",
        status: str = "draft",
        version_no: int = 1,
        parent_version_id: str | None = None,
    ) -> ScriptVersionModel:
        expected_hash = content_hash(content)
        with self.db.session() as session:
            existing = session.get(ScriptVersionModel, script_version_id)
            if existing is not None:
                if existing.content_hash != expected_hash or existing.content != content:
                    raise ContractViolation(
                        "script version identity was reused with different content"
                    )
                return existing
            latest = session.execute(
                select(ScriptVersionModel)
                .where(
                    ScriptVersionModel.project_id == project_id,
                    ScriptVersionModel.script_id == script_id,
                )
                .order_by(desc(ScriptVersionModel.version_no))
                .limit(1)
            ).scalar_one_or_none()
            if latest is not None and version_no <= latest.version_no:
                version_no = latest.version_no + 1
            if parent_version_id is None and latest is not None:
                parent_version_id = latest.id
            version = ScriptVersionModel(
                id=script_version_id,
                project_id=project_id,
                script_id=script_id,
                version_no=version_no,
                title=title,
                content=content,
                content_hash=expected_hash,
                parser_version=parser_version,
                schema_version=schema_version,
                status=status,
                parent_version_id=parent_version_id,
            )
            session.add(version)
            session.flush()
            return version

    def get_script_version(self, script_version_id: str) -> ScriptVersionModel | None:
        with self.db.session() as session:
            return session.get(ScriptVersionModel, script_version_id)

    def create_scene(self, **fields: Any) -> SceneModel:
        with self.db.session() as session:
            existing = session.get(SceneModel, fields["id"])
            if existing is None:
                existing = session.execute(
                    select(SceneModel).where(
                        SceneModel.script_version_id == fields["script_version_id"],
                        SceneModel.scene_id == fields["scene_id"],
                    )
                ).scalar_one_or_none()
            if existing is not None:
                for key in (
                    "script_version_id",
                    "scene_id",
                    "scene_no",
                    "source_start",
                    "source_end",
                ):
                    if getattr(existing, key) != fields[key]:
                        raise ContractViolation("scene identity was reused with different bounds")
                if existing.content_hash != fields["content_hash"]:
                    raise ContractViolation("scene identity was reused with different content")
                return existing
            script = session.get(ScriptVersionModel, fields["script_version_id"])
            if script is None:
                raise ContractViolation("scene belongs to an unknown script version")
            validate_source_range(
                source=script.content,
                source_start=fields["source_start"],
                source_end=fields["source_end"],
                source_text=fields["source_text"],
            )
            if fields["content_hash"] != content_hash(fields["source_text"]):
                raise ContractViolation("scene content hash does not match source text")
            scene = SceneModel(**fields)
            session.add(scene)
            session.flush()
            return scene

    def get_scenes(self, script_version_id: str) -> list[SceneModel]:
        with self.db.session() as session:
            return list(
                session.execute(
                    select(SceneModel)
                    .where(SceneModel.script_version_id == script_version_id)
                    .order_by(SceneModel.scene_no)
                ).scalars()
            )

    def create_import_preview(self, **fields: Any) -> ImportPreviewModel:
        """Persist an import preview as a request-scoped, confirmable object."""

        with self.db.session() as session:
            existing = session.get(ImportPreviewModel, fields["id"])
            if existing is not None:
                if existing.content_hash != fields["content_hash"]:
                    raise ContractViolation("preview identity was reused with different content")
                return existing
            preview = ImportPreviewModel(**fields)
            session.add(preview)
            session.flush()
            return preview

    def get_import_preview(self, preview_id: str) -> ImportPreviewModel | None:
        with self.db.session() as session:
            return session.get(ImportPreviewModel, preview_id)

    def update_import_preview(
        self,
        preview_id: str,
        *,
        scenes_json: list[dict[str, Any]],
        validation_json: dict[str, Any],
    ) -> ImportPreviewModel:
        with self.db.session() as session:
            preview = session.get(ImportPreviewModel, preview_id)
            if preview is None:
                raise KeyError(preview_id)
            if preview.status != "draft":
                raise ContractViolation("only draft previews can be edited")
            preview.scenes_json = scenes_json
            preview.validation_json = validation_json
            preview.updated_at = utcnow()
            session.flush()
            return preview

    def confirm_import_preview(
        self,
        preview_id: str,
        *,
        script_version_id: str,
    ) -> ScriptVersionModel:
        """Atomically turn a valid preview into a confirmed version and scenes."""

        with self.db.session() as session:
            preview = session.get(ImportPreviewModel, preview_id)
            if preview is None:
                raise KeyError(preview_id)
            if preview.status == "confirmed" and preview.confirmed_script_version_id:
                version = session.get(ScriptVersionModel, preview.confirmed_script_version_id)
                if version is not None:
                    return version
            if not preview.validation_json.get("valid"):
                raise ContractViolation("preview validation must pass before confirmation")

            latest = session.execute(
                select(ScriptVersionModel)
                .where(
                    ScriptVersionModel.project_id == preview.project_id,
                    ScriptVersionModel.script_id == preview.script_id,
                )
                .order_by(desc(ScriptVersionModel.version_no))
                .limit(1)
            ).scalar_one_or_none()
            version_no = (latest.version_no + 1) if latest is not None else 1
            existing = session.get(ScriptVersionModel, script_version_id)
            if existing is not None:
                if existing.content_hash != preview.content_hash:
                    raise ContractViolation(
                        "script version identity was reused with different content"
                    )
                version = existing
            else:
                version = ScriptVersionModel(
                    id=script_version_id,
                    project_id=preview.project_id,
                    script_id=preview.script_id,
                    version_no=version_no,
                    title=preview.title,
                    content=preview.content,
                    content_hash=preview.content_hash,
                    parser_version=preview.parser_version,
                    schema_version="script.v1",
                    status="confirmed",
                    parent_version_id=latest.id if latest is not None else None,
                    confirmed_at=utcnow(),
                )
                session.add(version)
                session.flush()

            for raw_scene in preview.scenes_json:
                validate_source_range(
                    source=version.content,
                    source_start=raw_scene["source_start"],
                    source_end=raw_scene["source_end"],
                    source_text=raw_scene["source_text"],
                )
                scene_id = stable_id("scene-record", version.id, raw_scene["scene_id"])
                scene = SceneModel(
                    id=scene_id,
                    script_version_id=version.id,
                    scene_id=raw_scene["scene_id"],
                    scene_no=raw_scene["scene_no"],
                    title=raw_scene["title"],
                    source_start=raw_scene["source_start"],
                    source_end=raw_scene["source_end"],
                    source_text=raw_scene["source_text"],
                    content_hash=content_hash(raw_scene["source_text"]),
                    schema_version="scene.v1",
                )
                existing_scene = session.get(SceneModel, scene_id)
                if existing_scene is None:
                    session.add(scene)

            preview.status = "confirmed"
            preview.confirmed_script_version_id = version.id
            preview.updated_at = utcnow()
            session.flush()
            return version

    def list_script_versions(
        self, *, project_id: str, script_id: str | None = None
    ) -> list[ScriptVersionModel]:
        with self.db.session() as session:
            stmt = select(ScriptVersionModel).where(ScriptVersionModel.project_id == project_id)
            if script_id is not None:
                stmt = stmt.where(ScriptVersionModel.script_id == script_id)
            return list(session.execute(stmt.order_by(ScriptVersionModel.version_no)).scalars())

    def compare_script_versions(self, first_id: str, second_id: str) -> dict[str, Any]:
        with self.db.session() as session:
            first = session.get(ScriptVersionModel, first_id)
            second = session.get(ScriptVersionModel, second_id)
            if first is None or second is None:
                raise KeyError(first_id if first is None else second_id)
            if (first.project_id, first.script_id) != (second.project_id, second.script_id):
                raise ContractViolation("script versions must belong to the same script")
            first_scenes = {
                item.scene_no: item
                for item in session.execute(
                    select(SceneModel).where(SceneModel.script_version_id == first.id)
                ).scalars()
            }
            second_scenes = {
                item.scene_no: item
                for item in session.execute(
                    select(SceneModel).where(SceneModel.script_version_id == second.id)
                ).scalars()
            }
            added = [
                second_scenes[number].scene_id
                for number in sorted(set(second_scenes) - set(first_scenes))
            ]
            removed = [
                first_scenes[number].scene_id
                for number in sorted(set(first_scenes) - set(second_scenes))
            ]
            changed = [
                second_scenes[number].scene_id
                for number in sorted(set(first_scenes) & set(second_scenes))
                if first_scenes[number].content_hash != second_scenes[number].content_hash
                or first_scenes[number].source_start != second_scenes[number].source_start
                or first_scenes[number].source_end != second_scenes[number].source_end
            ]
            return {
                "first_version_id": first.id,
                "second_version_id": second.id,
                "first_version_no": first.version_no,
                "second_version_no": second.version_no,
                "content_changed": first.content_hash != second.content_hash,
                "added_scene_ids": added,
                "removed_scene_ids": removed,
                "changed_scene_ids": changed,
            }

    def rollback_script_version(
        self,
        target_id: str,
        *,
        new_script_version_id: str,
        title: str | None = None,
    ) -> ScriptVersionModel:
        """Create a new confirmed version from a historical version."""

        with self.db.session() as session:
            target = session.get(ScriptVersionModel, target_id)
            if target is None:
                raise KeyError(target_id)
            if target.status != "confirmed":
                raise ContractViolation("only a confirmed script version can be rolled back to")
            latest = session.execute(
                select(ScriptVersionModel)
                .where(
                    ScriptVersionModel.project_id == target.project_id,
                    ScriptVersionModel.script_id == target.script_id,
                )
                .order_by(desc(ScriptVersionModel.version_no))
                .limit(1)
            ).scalar_one()
            version = session.get(ScriptVersionModel, new_script_version_id)
            if version is not None:
                return version
            version = ScriptVersionModel(
                id=new_script_version_id,
                project_id=target.project_id,
                script_id=target.script_id,
                version_no=latest.version_no + 1,
                title=title or target.title,
                content=target.content,
                content_hash=target.content_hash,
                parser_version=target.parser_version,
                schema_version=target.schema_version,
                status="confirmed",
                parent_version_id=latest.id,
                confirmed_at=utcnow(),
            )
            session.add(version)
            session.flush()
            scenes = session.execute(
                select(SceneModel).where(SceneModel.script_version_id == target.id)
            ).scalars()
            for source in scenes:
                session.add(
                    SceneModel(
                        id=stable_id("scene-record", version.id, source.scene_id),
                        script_version_id=version.id,
                        scene_id=source.scene_id,
                        scene_no=source.scene_no,
                        title=source.title,
                        source_start=source.source_start,
                        source_end=source.source_end,
                        source_text=source.source_text,
                        content_hash=source.content_hash,
                        schema_version=source.schema_version,
                    )
                )
            session.flush()
            return version

    def create_run(
        self,
        *,
        run_id: str,
        project_id: str,
        workflow_version_id: str,
        input_artifact_id: str | None,
        input_hash: str,
        correlation_id: str,
        context: dict[str, Any],
        step_names: Iterable[str],
        script_version_id: str | None = None,
    ) -> RunModel:
        step_names = list(step_names)
        with self.db.session() as session:
            run = RunModel(
                id=run_id,
                project_id=project_id,
                workflow_version_id=workflow_version_id,
                script_version_id=script_version_id,
                status="created",
                input_artifact_id=input_artifact_id,
                current_step=step_names[0] if step_names else None,
                correlation_id=correlation_id,
                input_hash=input_hash,
                context_json=context,
            )
            session.add(run)
            for step_name in step_names:
                step_id = stable_id("step", run_id, step_name)
                session.add(
                    StepExecutionModel(
                        id=step_id,
                        step_id=step_id,
                        run_id=run_id,
                        step_name=step_name,
                        status="pending",
                        input_hash=input_hash,
                    )
                )
                session.add(
                    TaskModel(
                        id=stable_id("task", run_id, step_name),
                        run_id=run_id,
                        name=step_name,
                        status="pending",
                        payload_json={"step_id": step_id},
                    )
                )
            session.flush()
            return run

    def get_run(self, run_id: str) -> RunModel | None:
        with self.db.session() as session:
            return session.get(RunModel, run_id)

    def get_workflow_version(self, workflow_version_id: str) -> WorkflowVersionModel | None:
        with self.db.session() as session:
            return session.get(WorkflowVersionModel, workflow_version_id)

    def list_runs(self, *, project_id: str | None = None) -> list[RunModel]:
        with self.db.session() as session:
            stmt = select(RunModel).order_by(desc(RunModel.created_at))
            if project_id:
                stmt = stmt.where(RunModel.project_id == project_id)
            return list(session.execute(stmt).scalars())

    def find_completed_by_fingerprint(
        self, project_id: str, workflow_version_id: str, input_hash: str
    ) -> RunModel | None:
        with self.db.session() as session:
            stmt = (
                select(RunModel)
                .where(
                    RunModel.project_id == project_id,
                    RunModel.workflow_version_id == workflow_version_id,
                    RunModel.input_hash == input_hash,
                    RunModel.status == "completed",
                )
                .order_by(desc(RunModel.created_at))
                .limit(1)
            )
            return session.execute(stmt).scalar_one_or_none()

    def update_run(self, run_id: str, **fields: Any) -> RunModel:
        with self.db.session() as session:
            run = session.get(RunModel, run_id)
            if run is None:
                raise KeyError(run_id)
            for key, value in fields.items():
                setattr(run, key, value)
            run.updated_at = utcnow()
            session.flush()
            return run

    def get_steps(self, run_id: str) -> list[StepExecutionModel]:
        with self.db.session() as session:
            return list(
                session.execute(
                    select(StepExecutionModel)
                    .where(StepExecutionModel.run_id == run_id)
                    .order_by(StepExecutionModel.id)
                ).scalars()
            )

    def get_step(self, run_id: str, step_name: str) -> StepExecutionModel | None:
        with self.db.session() as session:
            return session.execute(
                select(StepExecutionModel).where(
                    StepExecutionModel.run_id == run_id,
                    StepExecutionModel.step_name == step_name,
                )
            ).scalar_one_or_none()

    def get_step_by_id(self, step_id: str) -> StepExecutionModel | None:
        with self.db.session() as session:
            return session.get(StepExecutionModel, step_id)

    def update_step(self, step_id: str, **fields: Any) -> StepExecutionModel:
        with self.db.session() as session:
            step = session.get(StepExecutionModel, step_id)
            if step is None:
                raise KeyError(step_id)
            for key, value in fields.items():
                setattr(step, key, value)
            session.flush()
            return step

    def update_task_for_step(self, run_id: str, step_id: str, status: str) -> None:
        with self.db.session() as session:
            task = session.execute(
                select(TaskModel).where(
                    TaskModel.run_id == run_id,
                    TaskModel.payload_json["step_id"].as_string() == step_id,
                )
            ).scalar_one_or_none()
            if task is not None:
                task.status = status

    def create_attempt(self, **fields: Any) -> AttemptModel:
        with self.db.attempt_write_lock:
            with self.db.session() as session:
                self._begin_write_transaction(session, step_id=fields.get("step_id"))
                existing = session.execute(
                    select(AttemptModel).where(
                        AttemptModel.idempotency_key == fields["idempotency_key"]
                    )
                ).scalar_one_or_none()
                if existing is not None and existing.status in {"running", "succeeded"}:
                    return existing

                requested_attempt_no = int(fields["attempt_no"])
                latest_attempt_no = (
                    session.execute(
                        select(func.max(AttemptModel.attempt_no)).where(
                            AttemptModel.step_id == fields["step_id"]
                        )
                    ).scalar_one()
                    or 0
                )
                actual_attempt_no = max(requested_attempt_no, int(latest_attempt_no) + 1)
                if existing is not None or actual_attempt_no != requested_attempt_no:
                    fields = dict(fields)
                    fields["attempt_no"] = actual_attempt_no
                    snapshot_hash = content_hash(fields.get("input_snapshot", {}))
                    if actual_attempt_no != requested_attempt_no:
                        fields["id"] = stable_id(
                            "attempt",
                            fields["run_id"],
                            fields["step_id"],
                            actual_attempt_no,
                            snapshot_hash,
                        )
                    fields["idempotency_key"] = stable_id(
                        "attempt-idem",
                        fields["run_id"],
                        fields["step_id"],
                        actual_attempt_no,
                        snapshot_hash,
                    )
                attempt = AttemptModel(**fields)
                session.add(attempt)
                session.flush()
                return attempt

    def update_attempt(self, attempt_id: str, **fields: Any) -> AttemptModel:
        with self.db.session() as session:
            attempt = session.get(AttemptModel, attempt_id)
            if attempt is None:
                raise KeyError(attempt_id)
            for key, value in fields.items():
                setattr(attempt, key, value)
            session.flush()
            return attempt

    def get_attempts(self, run_id: str) -> list[AttemptModel]:
        with self.db.session() as session:
            return list(
                session.execute(
                    select(AttemptModel)
                    .where(AttemptModel.run_id == run_id)
                    .order_by(AttemptModel.started_at)
                ).scalars()
            )

    def find_success_by_idempotency(self, key: str) -> AttemptModel | None:
        with self.db.session() as session:
            return session.execute(
                select(AttemptModel)
                .where(
                    AttemptModel.idempotency_key == key,
                    AttemptModel.status == "succeeded",
                )
                .order_by(desc(AttemptModel.finished_at))
                .limit(1)
            ).scalar_one_or_none()

    def create_artifact(self, **fields: Any) -> ArtifactModel:
        with self.db.session() as session:
            existing = session.get(ArtifactModel, fields["id"])
            if existing is not None:
                if existing.content_hash != fields["content_hash"]:
                    raise ArtifactConflict("artifact identity was reused with a different hash")
                return existing
            duplicate = session.execute(
                select(ArtifactModel)
                .where(
                    ArtifactModel.run_id == fields.get("run_id"),
                    ArtifactModel.artifact_type == fields["artifact_type"],
                    ArtifactModel.content_hash == fields["content_hash"],
                    ArtifactModel.schema_version == fields["schema_version"],
                )
                .limit(1)
            ).scalar_one_or_none()
            if duplicate is not None:
                return duplicate
            artifact = ArtifactModel(**fields)
            session.add(artifact)
            session.flush()
            return artifact

    def get_artifact(self, artifact_id: str) -> ArtifactModel | None:
        with self.db.session() as session:
            return session.get(ArtifactModel, artifact_id)

    def get_artifacts(self, run_id: str) -> list[ArtifactModel]:
        with self.db.session() as session:
            return list(
                session.execute(
                    select(ArtifactModel)
                    .where(ArtifactModel.run_id == run_id)
                    .order_by(ArtifactModel.created_at)
                ).scalars()
            )

    def create_evidence(self, **fields: Any) -> EvidenceModel:
        with self.db.session() as session:
            script_version_id = fields.get("script_version_id")
            if not script_version_id:
                raise ContractViolation("script_version_id is required for new evidence")
            script = session.get(ScriptVersionModel, script_version_id)
            if script is None:
                raise ContractViolation("evidence belongs to an unknown script version")
            if fields["script_id"] != script.script_id:
                raise ContractViolation("evidence script_id does not match script version")
            validate_source_range(
                source=script.content,
                source_start=fields["source_start"],
                source_end=fields["source_end"],
                source_text=fields["source_text"],
            )
            if fields["content_hash"] != content_hash(fields["source_text"]):
                raise ContractViolation("evidence content hash does not match source text")
            scene_id = fields.get("scene_id")
            if scene_id:
                scene = session.execute(
                    select(SceneModel).where(
                        SceneModel.scene_id == scene_id,
                        SceneModel.script_version_id == script_version_id,
                    )
                ).scalar_one_or_none()
                if scene is None:
                    raise ContractViolation("evidence scene is not in the current script version")
            existing = session.get(EvidenceModel, fields["id"])
            if existing is not None:
                if existing.content_hash != fields["content_hash"]:
                    raise ContractViolation("evidence identity was reused with a different hash")
                return existing
            evidence = EvidenceModel(**fields)
            session.add(evidence)
            session.flush()
            return evidence

    def get_evidence(self, run_id: str) -> list[EvidenceModel]:
        with self.db.session() as session:
            return list(
                session.execute(
                    select(EvidenceModel).where(EvidenceModel.run_id == run_id)
                ).scalars()
            )

    def create_checkpoint(self, **fields: Any) -> CheckpointModel:
        with self.db.session() as session:
            checkpoint = CheckpointModel(**fields)
            session.add(checkpoint)
            session.flush()
            return checkpoint

    def latest_checkpoint(self, run_id: str) -> CheckpointModel | None:
        with self.db.session() as session:
            return session.execute(
                select(CheckpointModel)
                .where(CheckpointModel.run_id == run_id)
                .order_by(desc(CheckpointModel.sequence_no))
                .limit(1)
            ).scalar_one_or_none()

    def list_error_inbox(self) -> list[dict[str, Any]]:
        """Return durable work requiring operator attention.

        The inbox intentionally projects three different persisted facts into one
        read model: terminal/uncertain runs, unknown external calls, and pending
        human reviews. It does not mutate or auto-retry any item.
        """
        with self.db.session() as session:
            items: list[dict[str, Any]] = []
            runs = session.execute(
                select(RunModel)
                .where(
                    RunModel.status.in_(["failed", "needs_recovery"]),
                )
                .order_by(RunModel.updated_at)
            ).scalars()
            for run in runs:
                items.append(
                    {
                        "kind": "run",
                        "item_id": run.id,
                        "run_id": run.id,
                        "status": run.status,
                        "error_code": run.error_code,
                        "error_message": run.error_message,
                        "created_at": run.created_at.isoformat() if run.created_at else None,
                        "updated_at": run.updated_at.isoformat() if run.updated_at else None,
                    }
                )

            unknown_calls = session.execute(
                select(ExternalCallModel)
                .where(
                    ExternalCallModel.status.in_(["unknown", "reconciling"]),
                )
                .order_by(ExternalCallModel.updated_at)
            ).scalars()
            for call in unknown_calls:
                items.append(
                    {
                        "kind": "external_call",
                        "item_id": call.id,
                        "run_id": call.run_id,
                        "status": call.status,
                        "error_code": call.error_code,
                        "operation": call.operation,
                        "provider": call.provider,
                        "created_at": call.created_at.isoformat() if call.created_at else None,
                        "updated_at": call.updated_at.isoformat() if call.updated_at else None,
                    }
                )

            reviews = session.execute(
                select(ReviewTaskModel)
                .where(
                    ReviewTaskModel.status == "pending",
                )
                .order_by(ReviewTaskModel.created_at)
            ).scalars()
            for review in reviews:
                items.append(
                    {
                        "kind": "review",
                        "item_id": review.id,
                        "run_id": review.run_id,
                        "status": review.status,
                        "scene_id": review.scene_id,
                        "artifact_id": review.artifact_id,
                        "created_at": review.created_at.isoformat() if review.created_at else None,
                    }
                )
            return items

    def create_review(self, **fields: Any) -> ReviewTaskModel:
        with self.db.session() as session:
            if not fields.get("script_version_id"):
                run = session.get(RunModel, fields["run_id"])
                if run is not None:
                    fields["script_version_id"] = run.script_version_id
            review = ReviewTaskModel(**fields)
            session.add(review)
            session.flush()
            return review

    def get_reviews(self, run_id: str, *, status: str | None = None) -> list[ReviewTaskModel]:
        with self.db.session() as session:
            stmt = (
                select(ReviewTaskModel)
                .where(ReviewTaskModel.run_id == run_id)
                .order_by(ReviewTaskModel.created_at)
            )
            if status:
                stmt = stmt.where(ReviewTaskModel.status == status)
            return list(session.execute(stmt).scalars())

    def decide_review(
        self, review_id: str, *, status: str, reviewer: str, comment: str
    ) -> ReviewTaskModel:
        with self.db.session() as session:
            review = session.get(ReviewTaskModel, review_id)
            if review is None:
                raise KeyError(review_id)
            review.status = status
            review.reviewer = reviewer
            review.comment = comment
            review.decided_at = utcnow()
            session.flush()
            return review

    def create_event(
        self,
        run_id: str,
        event_type: str,
        payload: dict[str, Any],
        *,
        step_name: str | None = None,
        actor: str = "system",
        schema_version: str = "run-event.v1",
    ) -> RunEventModel:
        for retry_no in range(3):
            try:
                with self.db.event_write_lock:
                    with self.db.session() as session:
                        self._begin_write_transaction(session, run_id=run_id)
                        run = session.get(RunModel, run_id)
                        if run is None:
                            raise KeyError(run_id)
                        sequence = (
                            session.execute(
                                select(func.max(RunEventModel.sequence)).where(
                                    RunEventModel.run_id == run_id
                                )
                            ).scalar_one()
                            or 0
                        ) + 1
                        event = RunEventModel(
                            id=stable_id(
                                "event", run_id, sequence, event_type, content_hash(payload)
                            ),
                            run_id=run_id,
                            sequence=sequence,
                            event_type=event_type,
                            step_name=step_name,
                            payload_json=payload,
                            schema_version=schema_version,
                            correlation_id=run.correlation_id,
                            actor=actor,
                        )
                        session.add(event)
                        session.flush()
                        session.add(
                            OutboxEventModel(
                                id=stable_id("outbox", event.id),
                                event_id=event.id,
                                aggregate_type="run",
                                aggregate_id=run_id,
                                event_type=event_type,
                                payload_json=payload,
                                correlation_id=run.correlation_id,
                                status="pending",
                                idempotency_key=event.id,
                            )
                        )
                        session.flush()
                        return event
            except (IntegrityError, OperationalError):
                if retry_no == 2:
                    raise
                time.sleep(0.01 * (retry_no + 1))
        raise RuntimeError("event allocation retry exhausted")

    def get_events(self, run_id: str) -> list[RunEventModel]:
        with self.db.session() as session:
            return list(
                session.execute(
                    select(RunEventModel)
                    .where(RunEventModel.run_id == run_id)
                    .order_by(RunEventModel.sequence)
                ).scalars()
            )

    def get_outbox_events(self, *, status: str | None = None) -> list[OutboxEventModel]:
        with self.db.session() as session:
            stmt = select(OutboxEventModel).order_by(OutboxEventModel.created_at)
            if status:
                stmt = stmt.where(OutboxEventModel.status == status)
            return list(session.execute(stmt).scalars())

    def mark_outbox_published(self, outbox_id: str) -> OutboxEventModel:
        with self.db.session() as session:
            event = session.get(OutboxEventModel, outbox_id)
            if event is None:
                raise KeyError(outbox_id)
            if event.status == "published":
                return event
            if event.status != "pending":
                raise ContractViolation(f"outbox event is not publishable: {event.status}")
            event.status = "published"
            event.published_at = utcnow()
            session.flush()
            return event

    def create_external_call(self, **fields: Any) -> ExternalCallModel:
        fields.setdefault("generation", 1)
        for retry_no in range(3):
            try:
                with self.db.attempt_write_lock:
                    with self.db.session() as session:
                        self._begin_write_transaction(session, run_id=fields.get("run_id"))
                        existing = session.execute(
                            select(ExternalCallModel).where(
                                ExternalCallModel.idempotency_key == fields["idempotency_key"]
                            )
                        ).scalar_one_or_none()
                        if existing is not None:
                            if existing.operation != fields["operation"]:
                                raise ContractViolation(
                                    "external idempotency key reused for another operation"
                                )
                            return existing
                        call = ExternalCallModel(**fields)
                        session.add(call)
                        session.flush()
                        return call
            except (IntegrityError, OperationalError):
                if retry_no == 2:
                    raise
                time.sleep(0.01 * (retry_no + 1))
        raise RuntimeError("external call allocation retry exhausted")

    def _begin_write_transaction(
        self,
        session: Any,
        *,
        run_id: str | None = None,
        step_id: str | None = None,
    ) -> None:
        """Acquire the narrowest database-backed writer boundary available."""

        dialect = self.db.engine.dialect.name
        if dialect == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
            return
        if dialect == "postgresql":
            if run_id is not None:
                session.execute(
                    select(RunModel.id).where(RunModel.id == run_id).with_for_update()
                ).scalar_one()
            elif step_id is not None:
                session.execute(
                    select(StepExecutionModel.id)
                    .where(StepExecutionModel.step_id == step_id)
                    .with_for_update()
                ).scalar_one_or_none()

    def update_external_call(self, call_id: str, **fields: Any) -> ExternalCallModel:
        with self.db.session() as session:
            call = session.get(ExternalCallModel, call_id)
            if call is None:
                raise KeyError(call_id)
            if "status" in fields and fields["status"] != call.status:
                assert_external_call_transition(call.status, fields["status"])
            for key, value in fields.items():
                setattr(call, key, value)
            call.updated_at = utcnow()
            session.flush()
            return call

    def get_external_call(self, call_id: str) -> ExternalCallModel | None:
        with self.db.session() as session:
            return session.get(ExternalCallModel, call_id)

    def reconcile_external_call(
        self,
        call_id: str,
        *,
        outcome: str,
        provider_request_id: str | None,
        session_id: str | None,
        nonce: str,
        generation: int,
        response_json: dict[str, Any] | list[Any] | None,
        error_code: str | None,
    ) -> tuple[ExternalCallModel, bool]:
        """Apply a provider receipt exactly once after validating its fence."""

        call, duplicate = self.begin_external_reconciliation(
            call_id,
            outcome=outcome,
            provider_request_id=provider_request_id,
            session_id=session_id,
            nonce=nonce,
            generation=generation,
            response_json=response_json,
            error_code=error_code,
        )
        if duplicate:
            return call, True
        return self.finalize_external_reconciliation(
            call_id,
            outcome=outcome,
            error_code=error_code,
        ), False

    def begin_external_reconciliation(
        self,
        call_id: str,
        *,
        outcome: str,
        provider_request_id: str | None,
        session_id: str | None,
        nonce: str,
        generation: int,
        response_json: dict[str, Any] | list[Any] | None,
        error_code: str | None,
    ) -> tuple[ExternalCallModel, bool]:
        """Fence and claim an unknown call before committing its result locally."""

        allowed_outcomes = {
            ExternalCallStatus.SUCCEEDED.value,
            ExternalCallStatus.FAILED.value,
            ExternalCallStatus.ABANDONED.value,
        }
        if outcome not in allowed_outcomes:
            raise ContractViolation(f"unsupported reconciliation outcome: {outcome}")
        normalized_response = response_json if response_json is not None else {}
        with self.db.session() as session:
            call = session.get(ExternalCallModel, call_id)
            if call is None:
                raise KeyError(call_id)
            self._validate_external_receipt(
                call,
                provider_request_id=provider_request_id,
                session_id=session_id,
                nonce=nonce,
                generation=generation,
            )
            terminal = {
                ExternalCallStatus.SUCCEEDED.value,
                ExternalCallStatus.FAILED.value,
                ExternalCallStatus.ABANDONED.value,
            }
            if call.status in terminal:
                duplicate = (
                    call.status == outcome
                    and content_hash(call.response_json or {}) == content_hash(normalized_response)
                    and call.error_code == error_code
                )
                if duplicate:
                    return call, True
                raise ContractViolation("terminal external call received a conflicting receipt")
            if call.status != ExternalCallStatus.RECONCILING.value:
                assert_external_call_transition(call.status, ExternalCallStatus.RECONCILING.value)
                call.status = ExternalCallStatus.RECONCILING.value
            call.response_json = normalized_response
            call.error_code = error_code
            call.updated_at = utcnow()
            if provider_request_id and not call.provider_request_id:
                call.provider_request_id = provider_request_id
            if session_id and not call.session_id:
                call.session_id = session_id
            session.flush()
            return call, False

    def finalize_external_reconciliation(
        self, call_id: str, *, outcome: str, error_code: str | None
    ) -> ExternalCallModel:
        if outcome not in {
            ExternalCallStatus.SUCCEEDED.value,
            ExternalCallStatus.FAILED.value,
            ExternalCallStatus.ABANDONED.value,
        }:
            raise ContractViolation(f"unsupported reconciliation outcome: {outcome}")
        with self.db.session() as session:
            call = session.get(ExternalCallModel, call_id)
            if call is None:
                raise KeyError(call_id)
            if call.status != outcome:
                assert_external_call_transition(call.status, outcome)
                call.status = outcome
            call.error_code = error_code
            call.updated_at = utcnow()
            session.flush()
            return call

    @staticmethod
    def _validate_external_receipt(
        call: ExternalCallModel,
        *,
        provider_request_id: str | None,
        session_id: str | None,
        nonce: str,
        generation: int,
    ) -> None:
        if call.provider_request_id and call.provider_request_id != provider_request_id:
            raise ContractViolation("provider request callback does not match the external call")
        if call.session_id and call.session_id != session_id:
            raise ContractViolation("provider session callback does not match the external call")
        if call.nonce and call.nonce != nonce:
            raise ContractViolation("provider callback nonce does not match the external call")
        if call.generation != generation:
            raise ContractViolation("provider callback generation is stale")

    def get_external_calls(self, run_id: str) -> list[ExternalCallModel]:
        with self.db.session() as session:
            return list(
                session.execute(
                    select(ExternalCallModel)
                    .where(ExternalCallModel.run_id == run_id)
                    .order_by(ExternalCallModel.created_at)
                ).scalars()
            )

    def create_tool_call(self, **fields: Any) -> ToolCallModel:
        with self.db.session() as session:
            call = ToolCallModel(**fields)
            session.add(call)
            session.flush()
            return call

    def list_workflows(self) -> list[tuple[WorkflowDefinitionModel, WorkflowVersionModel]]:
        with self.db.session() as session:
            rows = session.execute(
                select(WorkflowDefinitionModel, WorkflowVersionModel).join(
                    WorkflowVersionModel,
                    WorkflowVersionModel.workflow_definition_id == WorkflowDefinitionModel.id,
                )
            ).all()
            return [(definition, version) for definition, version in rows]

    def publish_workflow_version(
        self,
        *,
        workflow_name: str,
        version: str,
        step_names: Iterable[str],
        description: str = "",
    ) -> WorkflowVersionModel:
        """Persist one active workflow version while retaining prior versions."""

        names = list(step_names)
        if not names:
            raise ContractViolation("workflow version must contain at least one step")
        with self.db.session() as session:
            definition = session.execute(
                select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.name == workflow_name)
            ).scalar_one_or_none()
            if definition is None:
                definition = WorkflowDefinitionModel(
                    id=stable_id("workflow", workflow_name),
                    name=workflow_name,
                    description=description,
                )
                session.add(definition)
                session.flush()
            elif description:
                definition.description = description
            existing = session.execute(
                select(WorkflowVersionModel).where(
                    WorkflowVersionModel.workflow_definition_id == definition.id,
                    WorkflowVersionModel.version == version,
                )
            ).scalar_one_or_none()
            if existing is None:
                existing = WorkflowVersionModel(
                    id=stable_id("workflow-version", workflow_name, version),
                    workflow_definition_id=definition.id,
                    version=version,
                    step_names=names,
                    is_active=True,
                )
                session.add(existing)
            else:
                existing.step_names = names
                existing.is_active = True
            session.execute(
                WorkflowVersionModel.__table__.update()
                .where(
                    WorkflowVersionModel.workflow_definition_id == definition.id,
                    WorkflowVersionModel.id != existing.id,
                )
                .values(is_active=False)
            )
            session.flush()
            return existing

    def serialize_model(self, model: Any) -> dict[str, Any]:
        data: dict[str, Any] = {}
        for column in model.__table__.columns:
            value = getattr(model, column.name)
            if hasattr(value, "isoformat"):
                value = value.isoformat()
            data[column.name] = value
        return data
