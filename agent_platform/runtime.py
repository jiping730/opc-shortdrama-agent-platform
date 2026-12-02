from __future__ import annotations

import copy
import json
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel

from .artifact_storage import ArtifactStore, build_artifact_store
from .config import Settings
from .db import Database, RunModel, StepExecutionModel
from .domain import (
    ContractViolation,
    ErrorCode,
    InvalidTransition,
    RunStatus,
    StepStatus,
    UnknownExternalCall,
    WorkflowStepError,
    assert_run_transition,
    assert_step_transition,
    content_hash,
    stable_id,
    utcnow,
)
from .observability import RuntimeMetrics, RuntimeTracer
from .providers import FakeModel, ModelProvider, ProviderCallMetadata, build_model_provider
from .repository import Repository
from .schemas import Evidence, Fact, Scene, Shot
from .script_processing.preview import ScriptProcessingService
from .security import SecurityService
from .workflows.base import WorkflowAdapter, WorkflowRegistry, assert_workflow_adapter
from .workflows.script_to_storyboard import ScriptToStoryboardAdapter


class SimulatedInterruption(RuntimeError):
    """Used by offline acceptance tests to model a worker process stopping."""


@dataclass
class RuntimeResult:
    run_id: str
    status: str
    paused_for_review: bool = False


class WorkflowRuntime:
    def __init__(
        self,
        *,
        database: Database | None = None,
        settings: Settings | None = None,
        model: ModelProvider | None = None,
        adapter: WorkflowAdapter | None = None,
        registry: WorkflowRegistry | None = None,
        artifact_store: ArtifactStore | None = None,
        metrics: RuntimeMetrics | None = None,
        tracer: RuntimeTracer | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.database = database or Database(self.settings)
        self.database.create_all()
        self.repository = Repository(self.database)
        self.security = SecurityService(self.database, settings=self.settings)
        self.script_processing = ScriptProcessingService(self.repository)
        self.model = model or build_model_provider(self.settings)
        self.metrics = metrics or RuntimeMetrics()
        self.tracer = tracer or RuntimeTracer()
        self.registry = registry or WorkflowRegistry()
        self.adapter = adapter or ScriptToStoryboardAdapter(self.model)
        assert_workflow_adapter(self.adapter)
        self.registry.register(self.adapter)
        self._definition = self.adapter.register()
        self._step_names = tuple(step.name for step in self._definition.steps)
        self._run_adapters: dict[str, WorkflowAdapter] = {}
        self.artifacts = artifact_store or build_artifact_store(self.settings)
        self.repository.ensure_defaults(
            list(self._step_names),
            workflow_name=self._definition.name,
            workflow_version=self._definition.version,
            workflow_description=self._definition.description,
        )

    @property
    def workflow_definition(self):
        return self._definition

    def preview_script(self, **kwargs: Any) -> Any:
        return self.script_processing.preview(**kwargs)

    def update_preview_scene(self, preview_id: str, scene_id: str, patch: Any) -> Any:
        return self.script_processing.update_scene(preview_id, scene_id, patch)

    def confirm_script_preview(self, preview_id: str) -> Any:
        return self.script_processing.confirm(preview_id)

    def get_script_version(self, script_version_id: str) -> Any:
        return self.script_processing.version(script_version_id)

    def compare_script_versions(self, first_id: str, second_id: str) -> dict[str, Any]:
        return self.script_processing.compare(first_id, second_id)

    def rollback_script_version(self, script_version_id: str, *, title: str | None = None) -> Any:
        return self.script_processing.rollback(script_version_id, title=title)

    def create_legacy_run(
        self,
        *,
        project_id: str,
        script: str,
        script_id: str = "script-1",
        title: str = "Untitled",
        workspace_id: str = "default-workspace",
        project_name: str | None = None,
        model_mode: str | None = None,
        idempotency_key: str | None = None,
        stop_after_step: str | None = None,
        defer_execution: bool = False,
    ) -> RuntimeResult:
        """Compatibility helper for pre-O2 callers; not the default Run API."""

        preview = self.preview_script(
            project_id=project_id,
            workspace_id=workspace_id,
            project_name=project_name,
            script_id=script_id,
            title=title,
            text=script,
        )
        version = self.confirm_script_preview(preview.id)
        return self.create_run(
            project_id=project_id,
            script_version_id=version.id,
            model_mode=model_mode,
            idempotency_key=idempotency_key,
            stop_after_step=stop_after_step,
            defer_execution=defer_execution,
        )

    def create_run(
        self,
        *,
        project_id: str,
        script_version_id: str,
        model_mode: str | None = None,
        idempotency_key: str | None = None,
        stop_after_step: str | None = None,
        defer_execution: bool = False,
    ) -> RuntimeResult:
        script_version = self.repository.get_script_version(script_version_id)
        if script_version is None:
            raise WorkflowStepError(
                ErrorCode.INVALID_INPUT,
                f"unknown script version: {script_version_id}",
            )
        if script_version.project_id != project_id:
            raise WorkflowStepError(
                ErrorCode.INVALID_INPUT,
                "script version does not belong to the requested project",
            )
        if script_version.status != "confirmed":
            raise WorkflowStepError(
                ErrorCode.INVALID_INPUT,
                "only a confirmed script version can start a run",
            )
        if model_mode and isinstance(self.model, FakeModel):
            # A request-specific provider copy prevents one Run from changing
            # the provider mode observed by another Run. Calls remain shared so
            # offline tests can inspect the single provider boundary.
            run_model = replace(self.model, mode=model_mode, calls=self.model.calls)
            run_adapter = copy.copy(self.adapter)
            setattr(run_adapter, "model", run_model)
        else:
            run_adapter = self.adapter
        input_hash = content_hash(
            {
                "script_version_id": script_version.id,
                "content_hash": script_version.content_hash,
                "model_mode": model_mode or "default",
            }
        )
        version = self.repository.ensure_defaults(
            list(self._step_names),
            workflow_name=self._definition.name,
            workflow_version=self._definition.version,
            workflow_description=self._definition.description,
        )
        existing = self.repository.find_completed_by_fingerprint(project_id, version.id, input_hash)
        if existing is not None:
            self.repository.create_event(
                existing.id, "run.idempotent_reuse", {"input_hash": input_hash}
            )
            return RuntimeResult(existing.id, existing.status)

        run_id = stable_id("run", project_id, version.id, input_hash, idempotency_key or "default")
        existing_run = self.repository.get_run(run_id)
        if existing_run is not None:
            return RuntimeResult(existing_run.id, existing_run.status)
        confirmed_scenes = [
            {
                "scene_id": scene.scene_id,
                "script_version_id": script_version.id,
                "scene_no": scene.scene_no,
                "title": scene.title,
                "source_start": scene.source_start,
                "source_end": scene.source_end,
                "source_text": scene.source_text,
                "evidence_ids": [
                    stable_id(
                        "evidence",
                        run_id,
                        script_version.script_id,
                        scene.scene_id,
                        scene.source_start,
                        scene.source_end,
                        scene.content_hash,
                    )
                ],
                "schema_version": "scene.v1",
            }
            for scene in self.repository.get_scenes(script_version.id)
        ]
        if not confirmed_scenes:
            raise WorkflowStepError(
                ErrorCode.INVALID_INPUT,
                "confirmed script version has no persisted scenes",
            )
        context = {
            "run_id": run_id,
            "script_id": script_version.script_id,
            "script_version_id": script_version.id,
            "parser_version": script_version.parser_version,
            "title": script_version.title,
            "script_text": script_version.content,
            "input_hash": input_hash,
            "revision": 1,
            "confirmed_scenes": confirmed_scenes,
            "scenes": [],
            "facts": [],
            "evidence": [],
            "shots": [],
            "storyboard": None,
            "rejected_scene_ids": [],
            "approved_scene_ids": [],
            "step_artifacts": {},
            "model_mode": model_mode,
        }
        self._run_adapters[run_id] = run_adapter
        self.repository.create_run(
            run_id=run_id,
            project_id=project_id,
            workflow_version_id=version.id,
            # PostgreSQL enforces artifacts.run_id -> runs.id. Create the run
            # first, then persist its input artifact and backfill this nullable
            # reference so both SQLite and PostgreSQL observe the same order.
            input_artifact_id=None,
            input_hash=input_hash,
            correlation_id=stable_id("corr", run_id),
            context=context,
            step_names=self._step_names,
            script_version_id=script_version_id,
        )
        input_artifact = self._create_artifact(
            run_id=run_id,
            artifact_type="script_input",
            value={
                "script_id": script_version.script_id,
                "script_version_id": script_version.id,
                "title": script_version.title,
                "text": script_version.content,
            },
            schema_version="script-input.v1",
            parents=[],
            metadata={"input_hash": input_hash},
        )
        self.repository.update_run(run_id, input_artifact_id=input_artifact.id)
        self.repository.create_event(
            run_id,
            "run.created",
            {"workflow": self.workflow_definition.name, "version": version.version},
        )
        context = self._call_adapter_context_hook(run_id, "start", context)
        self.repository.create_event(
            run_id, "workflow.started", {"workflow": self.workflow_definition.name}
        )
        self._set_run_status(run_id, RunStatus.QUEUED, reason="created")
        if defer_execution:
            return RuntimeResult(run_id, RunStatus.QUEUED.value)
        return self.execute_run(run_id, stop_after_step=stop_after_step)

    def create_character_sheet_run(
        self,
        *,
        project_id: str,
        source_run_id: str,
        idempotency_key: str | None = None,
        stop_after_step: str | None = None,
        defer_execution: bool = False,
    ) -> RuntimeResult:
        """Start a character-sheet Run from a completed storyboard Run.

        This is a workflow-specific input adapter. Execution, persistence,
        checkpoints, attempts and reviews still use the shared Runtime path.
        """

        source_run = self.repository.get_run(source_run_id)
        if source_run is None:
            raise WorkflowStepError(
                ErrorCode.CHARACTER_SHEET_LINEAGE_INVALID,
                "source storyboard Run does not exist",
            )
        if source_run.project_id != project_id:
            raise WorkflowStepError(
                ErrorCode.CHARACTER_SHEET_LINEAGE_INVALID,
                "source storyboard Run belongs to another project",
            )
        if source_run.status != RunStatus.COMPLETED.value:
            raise WorkflowStepError(
                ErrorCode.CHARACTER_SHEET_SOURCE_NOT_READY,
                "source storyboard Run must be completed",
            )
        script_version = self.repository.get_script_version(source_run.script_version_id)
        if script_version is None:
            raise WorkflowStepError(
                ErrorCode.CHARACTER_SHEET_LINEAGE_INVALID,
                "source storyboard Run has no ScriptVersion",
            )
        source = self._character_sheet_source(source_run, script_version)
        source_validator = getattr(self.adapter, "validate_source", None)
        if callable(source_validator):
            source_validator(source)
        version = self.repository.ensure_defaults(
            list(self._step_names),
            workflow_name=self._definition.name,
            workflow_version=self._definition.version,
            workflow_description=self._definition.description,
        )
        input_hash = content_hash(
            {
                "source_run_id": source_run.id,
                "source_input_hash": source_run.input_hash,
                "source_script_version_id": script_version.id,
                "workflow_version_id": version.id,
            }
        )
        existing = self.repository.find_completed_by_fingerprint(project_id, version.id, input_hash)
        if existing is not None:
            self._run_adapters[existing.id] = self.adapter
            self.repository.create_event(
                existing.id, "run.idempotent_reuse", {"input_hash": input_hash}
            )
            return RuntimeResult(existing.id, existing.status)
        run_id = stable_id("run", project_id, version.id, input_hash, idempotency_key or "default")
        existing_run = self.repository.get_run(run_id)
        if existing_run is not None:
            self._run_adapters[existing_run.id] = self.adapter
            return RuntimeResult(existing_run.id, existing_run.status)
        context = {
            "run_id": run_id,
            "source_run_id": source_run.id,
            "project_id": project_id,
            "script_version_id": script_version.id,
            "input_hash": input_hash,
            "revision": 1,
            "source": source,
            "character_facts": [],
            "character_sheet": None,
            "characters": [],
            "rejected_character_ids": [],
            "approved_character_ids": [],
            "selective_retry_active": False,
            "step_artifacts": {},
        }
        self._run_adapters[run_id] = self.adapter
        self.repository.create_run(
            run_id=run_id,
            project_id=project_id,
            workflow_version_id=version.id,
            input_artifact_id=None,
            input_hash=input_hash,
            correlation_id=stable_id("corr", run_id),
            context=context,
            step_names=self._step_names,
            script_version_id=script_version.id,
        )
        input_artifact = self._create_artifact(
            run_id=run_id,
            artifact_type="character_sheet_source",
            value={
                "source_run_id": source_run.id,
                "script_version_id": script_version.id,
                "source_hash": source["source_hash"],
                "source_artifact_ids": source["artifact_ids"],
            },
            schema_version="character-sheet-source.v1",
            parents=list(source["artifact_ids"]),
            metadata={"input_hash": input_hash},
        )
        self.repository.update_run(run_id, input_artifact_id=input_artifact.id)
        self.repository.create_event(
            run_id,
            "run.created",
            {"workflow": self.workflow_definition.name, "version": version.version},
        )
        context = self._call_adapter_context_hook(run_id, "start", context)
        self.repository.create_event(
            run_id, "workflow.started", {"workflow": self.workflow_definition.name}
        )
        self._set_run_status(run_id, RunStatus.QUEUED, reason="created")
        if defer_execution:
            return RuntimeResult(run_id, RunStatus.QUEUED.value)
        return self.execute_run(run_id, stop_after_step=stop_after_step)

    def _character_sheet_source(self, source_run: RunModel, script_version: Any) -> dict[str, Any]:
        source_context = dict(source_run.context_json or {})
        step_artifacts = dict(source_context.get("step_artifacts") or {})
        scene_artifact = step_artifacts.get("split_script")
        facts_artifact = step_artifacts.get("extract_facts")
        storyboard_artifact = step_artifacts.get("adopt_result") or step_artifacts.get(
            "validate_storyboard"
        )
        if not all((scene_artifact, facts_artifact, storyboard_artifact)):
            raise WorkflowStepError(
                ErrorCode.CHARACTER_SHEET_LINEAGE_INVALID,
                "source storyboard Run has incomplete adopted Artifact lineage",
            )
        artifact_ids = [scene_artifact, facts_artifact, storyboard_artifact]
        evidence = [
            {
                "evidence_id": item.id,
                "script_version_id": item.script_version_id,
                "scene_id": item.scene_id,
                "source_start": item.source_start,
                "source_end": item.source_end,
                "source_text": item.source_text,
            }
            for item in self.repository.get_evidence(source_run.id)
        ]
        facts = []
        for raw_fact in source_context.get("facts", []):
            fact = dict(raw_fact)
            fact["source_artifact_ids"] = [facts_artifact]
            facts.append(fact)
        workflow_version = self.repository.get_workflow_version(source_run.workflow_version_id)
        return {
            "run_id": source_run.id,
            "project_id": source_run.project_id,
            "script_version_id": script_version.id,
            "workflow_version": workflow_version.version if workflow_version else "1.0.0",
            "status": source_run.status,
            "source_text": script_version.content,
            "source_hash": script_version.content_hash,
            "artifact_ids": artifact_ids,
            "artifact_run_ids": {artifact_id: source_run.id for artifact_id in artifact_ids},
            "scenes": [dict(scene) for scene in source_context.get("scenes", [])],
            "evidence": evidence,
            "facts": facts,
        }

    def execute_run(self, run_id: str, *, stop_after_step: str | None = None) -> RuntimeResult:
        run = self._require_run(run_id)
        if run.status in {RunStatus.CANCELLED.value, RunStatus.COMPLETED.value}:
            return RuntimeResult(run_id, run.status)
        if run.status == RunStatus.WAITING_REVIEW.value:
            return RuntimeResult(run_id, run.status, paused_for_review=True)
        if run.status in {RunStatus.CREATED.value, RunStatus.QUEUED.value, RunStatus.PAUSED.value}:
            self._set_run_status(run_id, RunStatus.RUNNING, reason="worker_started")
        elif run.status in {RunStatus.FAILED.value, RunStatus.NEEDS_RECOVERY.value}:
            self._set_run_status(run_id, RunStatus.QUEUED, reason="worker_restart")
            self._set_run_status(run_id, RunStatus.RUNNING, reason="worker_started")
        run = self._require_run(run_id)
        context = dict(run.context_json or {})
        steps = self._ordered_steps(
            run_id, selective_retry=bool(context.get("selective_retry_active"))
        )

        for step in steps:
            if step.status == StepStatus.SUCCEEDED.value or step.status == StepStatus.SKIPPED.value:
                continue
            if self._require_run(run_id).status == RunStatus.PAUSED.value:
                return RuntimeResult(run_id, RunStatus.PAUSED.value)
            if step.status == StepStatus.WAITING_REVIEW.value:
                return RuntimeResult(run_id, RunStatus.WAITING_REVIEW.value, paused_for_review=True)
            if step.status == StepStatus.UNKNOWN.value:
                self._set_run_status(
                    run_id, RunStatus.NEEDS_RECOVERY, reason="unknown_external_call"
                )
                return RuntimeResult(run_id, RunStatus.NEEDS_RECOVERY.value)
            self._execute_step(run_id, step, context)
            run = self._require_run(run_id)
            context = dict(run.context_json or {})
            fresh_step = self.repository.get_step(run_id, step.step_name)
            if fresh_step and fresh_step.status not in {
                StepStatus.SUCCEEDED.value,
                StepStatus.SKIPPED.value,
                StepStatus.WAITING_REVIEW.value,
            }:
                # Another worker owns the running Attempt. Do not advance the
                # local loop and accidentally execute a downstream step.
                return RuntimeResult(
                    run_id,
                    run.status,
                    paused_for_review=run.status == RunStatus.WAITING_REVIEW.value,
                )
            if stop_after_step == step.step_name:
                raise SimulatedInterruption(f"simulated worker interruption after {step.step_name}")
            if run.status in {
                RunStatus.WAITING_REVIEW.value,
                RunStatus.PAUSED.value,
                RunStatus.NEEDS_RECOVERY.value,
                RunStatus.FAILED.value,
            }:
                return RuntimeResult(
                    run_id,
                    run.status,
                    paused_for_review=run.status == RunStatus.WAITING_REVIEW.value,
                )

        self._set_run_status(run_id, RunStatus.COMPLETED, reason="all_steps_succeeded")
        self.repository.create_event(run_id, "run.completed", {"run_id": run_id})
        return RuntimeResult(run_id, RunStatus.COMPLETED.value)

    def _execute_step(self, run_id: str, step: StepExecutionModel, context: dict[str, Any]) -> None:
        step_name = step.step_name
        self.metrics.increment("steps.started")
        input_snapshot = self._step_input_snapshot(step_name, context)
        input_hash = content_hash(input_snapshot)
        idem_key = stable_id(
            "attempt", run_id, self._require_run(run_id).workflow_version_id, step_name, input_hash
        )
        previous = self.repository.find_success_by_idempotency(idem_key)
        if previous is not None and previous.output_artifact_id:
            self.repository.update_step(
                step.id,
                status=StepStatus.SUCCEEDED.value,
                input_hash=input_hash,
                output_artifact_id=previous.output_artifact_id,
                current_attempt=step.current_attempt,
            )
            self.repository.create_event(
                run_id,
                "step.reused",
                {"step": step_name, "attempt_id": previous.id},
                step_name=step_name,
            )
            self.metrics.increment("steps.reused")
            artifact = self.repository.get_artifact(previous.output_artifact_id)
            if artifact and artifact.content:
                prior_result = json.loads(artifact.content)
                context = self._apply_step_result(step_name, prior_result, context, run_id)
                context.setdefault("step_artifacts", {})[step_name] = artifact.id
                self.repository.update_run(run_id, context_json=context)
            self._advance(run_id, step_name, context, previous.output_artifact_id)
            return

        attempt_no = 1 + sum(
            1 for item in self.repository.get_attempts(run_id) if item.step_id == step.step_id
        )
        attempt_id = stable_id("attempt", run_id, step_name, attempt_no, input_hash)
        self._set_step(
            step.id,
            StepStatus.RUNNING,
            started_at=utcnow(),
            input_hash=input_hash,
            current_attempt=attempt_no,
        )
        attempt = self.repository.create_attempt(
            id=attempt_id,
            step_id=step.step_id,
            run_id=run_id,
            workflow_version_id=self._require_run(run_id).workflow_version_id,
            script_version_id=self._require_run(run_id).script_version_id,
            attempt_no=attempt_no,
            input_snapshot=input_snapshot,
            output_artifact_id=None,
            model_version=getattr(self.model, "version", None),
            prompt_version="platform-default-v1",
            idempotency_key=idem_key,
            status="running",
            error_type=None,
            schema_version="attempt.v1",
        )
        if attempt.id != attempt_id:
            self.repository.create_event(
                run_id,
                "attempt.reused",
                {"step": step_name, "attempt_id": attempt.id, "status": attempt.status},
                step_name=step_name,
            )
            return
        attempt_no = attempt.attempt_no
        attempt_id = attempt.id
        idem_key = attempt.idempotency_key
        if step.current_attempt != attempt_no:
            self.repository.update_step(step.id, current_attempt=attempt_no)
        external_call_id: str | None = None
        if step_name in {"extract_facts", "generate_storyboard", "revise_rejected_scenes"}:
            external_call_id = stable_id("external", run_id, step_name, attempt_no)
            provider = getattr(self._adapter_for_run(run_id), "model", self.model)
            self.repository.create_external_call(
                id=external_call_id,
                run_id=run_id,
                provider=getattr(provider, "name", "unknown"),
                operation=step_name,
                attempt_no=attempt_no,
                request_json={"step": step_name, "input_hash": input_hash},
                response_json=None,
                status="submitted",
                error_code=None,
                idempotency_key=idem_key,
                provider_request_id=None,
                session_id=getattr(provider, "session_id", None),
                nonce=stable_id("external-nonce", idem_key),
                generation=1,
                correlation_id=self._require_run(run_id).correlation_id,
            )
        self.repository.create_event(
            run_id,
            "step.started",
            {"step": step_name, "attempt_id": attempt_id},
            step_name=step_name,
        )
        try:
            adapter = self._adapter_for_run(run_id)
            with self.tracer.span(
                "workflow.step",
                {
                    "run.id": run_id,
                    "workflow.step": step_name,
                    "attempt.id": attempt_id,
                },
            ):
                provider_result = adapter.execute_step(step_name, context)
            self._sync_provider_metadata(run_id, external_call_id, adapter)
            result = self._normalize(adapter.validate(step_name, provider_result))
            previous_step = self._previous_step(step_name)
            if step_name == self._review_trigger_step_name(run_id) and context.get(
                "selective_retry_active"
            ):
                previous_step = self._revision_step_name(run_id)
            artifact = self._create_artifact(
                run_id=run_id,
                artifact_type=step_name,
                value=result,
                schema_version=f"{step_name}.v1",
                parents=[context.get("step_artifacts", {}).get(previous_step)]
                if previous_step
                else [],
                metadata={"attempt_id": attempt_id, "input_hash": input_hash},
            )
            context = self._apply_step_result(step_name, result, context, run_id)
            context.setdefault("step_artifacts", {})[step_name] = artifact.id
            self.repository.update_run(
                run_id, context_json=context, current_step=self._next_step(step_name)
            )
            if external_call_id:
                self.repository.update_external_call(
                    external_call_id, status="succeeded", response_json={"artifact_id": artifact.id}
                )
            self.repository.update_attempt(
                attempt.id, status="succeeded", output_artifact_id=artifact.id, finished_at=utcnow()
            )
            self._set_step(
                step.id,
                StepStatus.SUCCEEDED,
                output_artifact_id=artifact.id,
                finished_at=utcnow(),
                error_code=None,
            )
            self.repository.create_event(
                run_id,
                "step.succeeded",
                {"step": step_name, "artifact_id": artifact.id},
                step_name=step_name,
            )
            self.metrics.increment("steps.succeeded")
            if external_call_id:
                self.metrics.increment("external_calls.succeeded")
            self._checkpoint(run_id, step_name, context, [artifact.id])
            if step_name == self._review_step_name(run_id):
                self._create_reviews_for_context(run_id, context, artifact.id)
                self._set_step(step.id, StepStatus.WAITING_REVIEW, finished_at=utcnow())
                self._set_run_status(
                    run_id, RunStatus.WAITING_REVIEW, reason="human_review_required"
                )
            elif step_name == self._review_trigger_step_name(run_id) and context.get(
                "selective_retry_active"
            ):
                self._create_reviews_for_context(run_id, context, artifact.id)
                wait_step = self.repository.get_step(run_id, self._review_step_name(run_id))
                if wait_step and wait_step.status == StepStatus.SUCCEEDED.value:
                    self._set_step(wait_step.id, StepStatus.WAITING_REVIEW, finished_at=utcnow())
                self._set_run_status(
                    run_id, RunStatus.WAITING_REVIEW, reason="selective_retry_review"
                )
        except UnknownExternalCall as exc:
            self.metrics.increment("steps.unknown")
            self.metrics.increment("external_calls.unknown")
            self._sync_provider_metadata(run_id, external_call_id, adapter)
            if external_call_id:
                self.repository.update_external_call(
                    external_call_id,
                    status="unknown",
                    error_code=ErrorCode.EXTERNAL_RESULT_UNKNOWN.value,
                )
            self.repository.update_attempt(
                attempt.id,
                status="unknown",
                error_type=ErrorCode.EXTERNAL_RESULT_UNKNOWN.value,
                error_message=str(exc),
                finished_at=utcnow(),
            )
            self._set_step(
                step.id,
                StepStatus.UNKNOWN,
                error_code=ErrorCode.EXTERNAL_RESULT_UNKNOWN.value,
                finished_at=utcnow(),
            )
            self.repository.create_event(
                run_id,
                "external_call.unknown",
                {"step": step_name, "attempt_id": attempt_id},
                step_name=step_name,
            )
            self._set_run_status(run_id, RunStatus.NEEDS_RECOVERY, reason="external_result_unknown")
        except WorkflowStepError as exc:
            self.metrics.increment("steps.failed")
            self.metrics.increment(f"errors.{exc.code.value}")
            self._sync_provider_metadata(run_id, external_call_id, adapter)
            if exc.code == ErrorCode.TIMEOUT and external_call_id:
                # A provider timeout cannot prove that the remote side did not
                # execute. Preserve the attempt and require reconciliation.
                self.repository.update_external_call(
                    external_call_id,
                    status="unknown",
                    error_code=ErrorCode.EXTERNAL_RESULT_UNKNOWN.value,
                )
                self.repository.update_attempt(
                    attempt.id,
                    status="unknown",
                    error_type=ErrorCode.EXTERNAL_RESULT_UNKNOWN.value,
                    error_message=str(exc),
                    finished_at=utcnow(),
                )
                self._set_step(
                    step.id,
                    StepStatus.UNKNOWN,
                    error_code=ErrorCode.EXTERNAL_RESULT_UNKNOWN.value,
                    finished_at=utcnow(),
                )
                self.repository.create_event(
                    run_id,
                    "external_call.unknown",
                    {"step": step_name, "attempt_id": attempt_id, "reason": "timeout"},
                    step_name=step_name,
                )
                self._set_run_status(run_id, RunStatus.NEEDS_RECOVERY, reason="timeout_unknown")
                self.metrics.increment("steps.unknown")
                self.metrics.increment("external_calls.unknown")
                return
            if external_call_id:
                self.repository.update_external_call(
                    external_call_id, status="failed", error_code=exc.code.value
                )
            self.repository.update_attempt(
                attempt.id,
                status="failed",
                error_type=exc.code.value,
                error_message=str(exc),
                finished_at=utcnow(),
            )
            self._set_step(
                step.id, StepStatus.FAILED, error_code=exc.code.value, finished_at=utcnow()
            )
            self.repository.create_event(
                run_id,
                "step.failed",
                {"step": step_name, "error_code": exc.code.value, "message": str(exc)},
                step_name=step_name,
            )
            self.repository.update_run(run_id, error_code=exc.code.value, error_message=str(exc))
            self._set_run_status(run_id, RunStatus.FAILED, reason=exc.code.value)
        except Exception as exc:  # pragma: no cover - defensive boundary
            self.metrics.increment("steps.failed")
            self.metrics.increment("errors.unexpected_error")
            self._sync_provider_metadata(run_id, external_call_id, adapter)
            if external_call_id:
                self.repository.update_external_call(
                    external_call_id, status="failed", error_code=ErrorCode.UNEXPECTED_ERROR.value
                )
            self.repository.update_attempt(
                attempt.id,
                status="failed",
                error_type=ErrorCode.UNEXPECTED_ERROR.value,
                error_message=str(exc),
                finished_at=utcnow(),
            )
            self._set_step(
                step.id,
                StepStatus.FAILED,
                error_code=ErrorCode.UNEXPECTED_ERROR.value,
                finished_at=utcnow(),
            )
            self.repository.create_event(
                run_id,
                "step.failed",
                {"step": step_name, "error_code": ErrorCode.UNEXPECTED_ERROR.value},
                step_name=step_name,
            )
            self.repository.update_run(
                run_id, error_code=ErrorCode.UNEXPECTED_ERROR.value, error_message=str(exc)
            )
            self._set_run_status(run_id, RunStatus.FAILED, reason="unexpected_error")

    def approve_review(self, review_id: str, reviewer: str, comment: str = "") -> RuntimeResult:
        review = self._review(review_id)
        if review.status != "pending":
            raise ValueError("review is already decided")
        review = self.repository.decide_review(
            review_id, status="approved", reviewer=reviewer, comment=comment
        )
        self.repository.create_event(
            review.run_id,
            "review.approved",
            {"review_id": review_id, "scene_id": review.scene_id, "reviewer": reviewer},
        )
        pending = self.repository.get_reviews(review.run_id, status="pending")
        if pending:
            return RuntimeResult(
                review.run_id, RunStatus.WAITING_REVIEW.value, paused_for_review=True
            )
        run = self._require_run(review.run_id)
        rejected = self.repository.get_reviews(review.run_id, status="rejected")
        if rejected and not dict(run.context_json or {}).get("selective_retry_active"):
            return RuntimeResult(
                review.run_id, RunStatus.WAITING_REVIEW.value, paused_for_review=True
            )
        self._finish_review_gate(review.run_id)
        return self.execute_run(review.run_id)

    def reject_review(self, review_id: str, reviewer: str, comment: str = "") -> RuntimeResult:
        review = self._review(review_id)
        if review.status != "pending":
            raise ValueError("review is already decided")
        review = self.repository.decide_review(
            review_id, status="rejected", reviewer=reviewer, comment=comment
        )
        self.repository.create_event(
            review.run_id,
            "review.rejected",
            {
                "review_id": review_id,
                "scene_id": review.scene_id,
                "reviewer": reviewer,
                "comment": comment,
            },
        )
        self.repository.update_run(
            review.run_id,
            error_code=ErrorCode.REVIEW_REJECTED.value,
            error_message=comment or "review rejected",
        )
        return RuntimeResult(review.run_id, RunStatus.WAITING_REVIEW.value, paused_for_review=True)

    def retry(
        self, run_id: str, *, step_name: str | None = None, scene_ids: list[str] | None = None
    ) -> RuntimeResult:
        run = self._require_run(run_id)
        scene_ids = scene_ids or []
        if scene_ids:
            rejected = [
                review
                for review in self.repository.get_reviews(run_id, status="rejected")
                if review.scene_id in scene_ids
            ]
            if set(review.scene_id for review in rejected) != set(scene_ids):
                raise WorkflowStepError(
                    ErrorCode.REVIEW_REJECTED, "retry scenes must have rejected review tasks"
                )
            context = dict(run.context_json or {})
            prepare_retry = getattr(self._adapter_for_run(run_id), "prepare_selective_retry", None)
            if callable(prepare_retry):
                context = prepare_retry(context, list(scene_ids))
                if not isinstance(context, dict):
                    raise TypeError(
                        "workflow adapter prepare_selective_retry() must return a context"
                    )
            else:
                context["rejected_scene_ids"] = list(scene_ids)
                context["revision"] = int(context.get("revision", 1)) + 1
                context["selective_retry_active"] = True
            self.repository.update_run(run_id, context_json=context)
            revision_step_name = self._revision_step_name(run_id)
            revise_step = self.repository.get_step(run_id, revision_step_name)
            if revise_step and revise_step.status == StepStatus.SUCCEEDED.value:
                self.repository.update_step(
                    revise_step.id,
                    status=StepStatus.PENDING.value,
                    output_artifact_id=None,
                    error_code=None,
                )
            wait_step = self.repository.get_step(run_id, self._review_step_name(run_id))
            if wait_step:
                if wait_step.status == StepStatus.WAITING_REVIEW.value:
                    self._set_step(
                        wait_step.id,
                        StepStatus.SUCCEEDED,
                        output_artifact_id=wait_step.output_artifact_id,
                    )
                elif wait_step.status != StepStatus.SUCCEEDED.value:
                    self.repository.update_step(
                        wait_step.id,
                        status=StepStatus.SUCCEEDED.value,
                        output_artifact_id=wait_step.output_artifact_id,
                    )
            validate_step = self.repository.get_step(run_id, self._review_trigger_step_name(run_id))
            if validate_step and validate_step.status == StepStatus.SUCCEEDED.value:
                self._set_step(validate_step.id, StepStatus.PENDING, output_artifact_id=None)
            self._set_run_status(run_id, RunStatus.QUEUED, reason="selective_scene_retry")
            return self.execute_run(run_id)

        target = step_name or next(
            (
                s.step_name
                for s in self.repository.get_steps(run_id)
                if s.status == StepStatus.FAILED.value
            ),
            None,
        )
        if not target:
            raise WorkflowStepError(ErrorCode.INVALID_INPUT, "no failed step to retry")
        step = self.repository.get_step(run_id, target)
        if step is None:
            raise WorkflowStepError(ErrorCode.INVALID_INPUT, f"unknown step: {target}")
        if step.status == StepStatus.UNKNOWN.value:
            raise WorkflowStepError(
                ErrorCode.EXTERNAL_RESULT_UNKNOWN,
                "unknown external result requires reconciliation before retry",
            )
        if step.status != StepStatus.FAILED.value:
            raise WorkflowStepError(ErrorCode.INVALID_INPUT, f"step is not failed: {target}")
        self._set_step(step.id, StepStatus.QUEUED, error_code=None, finished_at=None)
        self.repository.update_run(run_id, error_code=None, error_message=None, current_step=target)
        self._set_run_status(run_id, RunStatus.QUEUED, reason="selective_step_retry")
        return self.execute_run(run_id)

    def reconcile_external_call(
        self,
        call_id: str,
        *,
        outcome: str,
        provider_request_id: str | None,
        nonce: str,
        generation: int,
        session_id: str | None = None,
        result: Any | None = None,
        error_code: str | None = None,
        actor: str = "operator",
    ) -> RuntimeResult:
        """Confirm an unknown provider call without blindly replaying it."""

        call = self.repository.get_external_call(call_id)
        if call is None:
            raise KeyError(call_id)
        run = self._require_run(call.run_id)
        session_id = session_id or call.session_id
        normalized_result: Any = result if result is not None else {}
        if outcome == "succeeded":
            if result is None:
                raise WorkflowStepError(
                    ErrorCode.INVALID_INPUT,
                    "a succeeded reconciliation requires the provider result",
                )
            adapter = self._adapter_for_run(call.run_id)
            try:
                normalized_result = self._normalize(adapter.validate(call.operation, result))
            except WorkflowStepError:
                raise
            except Exception as exc:
                raise WorkflowStepError(
                    ErrorCode.SCHEMA_VALIDATION_FAILED,
                    f"reconciled provider result failed validation: {exc}",
                ) from exc
        try:
            reconcile = (
                self.repository.begin_external_reconciliation
                if outcome == "succeeded"
                else self.repository.reconcile_external_call
            )
            reconciled, duplicate = reconcile(
                call_id,
                outcome=outcome,
                provider_request_id=provider_request_id,
                session_id=session_id,
                nonce=nonce,
                generation=generation,
                response_json=normalized_result,
                error_code=error_code,
            )
        except ContractViolation as exc:
            self.repository.create_event(
                call.run_id,
                "external_call.stale_callback_rejected",
                {"external_call_id": call_id, "reason": str(exc)},
                actor=actor,
            )
            raise
        if duplicate:
            self.repository.create_event(
                call.run_id,
                "external_call.duplicate_receipt",
                {"external_call_id": call_id, "outcome": outcome},
                actor=actor,
            )
            return RuntimeResult(
                run.id,
                run.status,
                paused_for_review=run.status == RunStatus.WAITING_REVIEW.value,
            )

        if outcome == "succeeded":
            try:
                self._commit_reconciled_external_result(reconciled, normalized_result)
                self.repository.finalize_external_reconciliation(
                    call_id, outcome=outcome, error_code=error_code
                )
            except Exception as exc:
                self.repository.create_event(
                    run.id,
                    "external_call.local_commit_failed",
                    {"external_call_id": call_id, "error_type": type(exc).__name__},
                    actor=actor,
                )
                raise WorkflowStepError(
                    ErrorCode.PERSISTENCE_ERROR,
                    "provider result was fenced but local commit failed; "
                    "reconciliation remains required",
                ) from exc
            self.repository.create_event(
                run.id,
                "external_call.reconciled",
                {"external_call_id": call_id, "outcome": outcome},
                actor=actor,
            )
            current = self._require_run(run.id)
            if current.status == RunStatus.NEEDS_RECOVERY.value:
                self._set_run_status(run.id, RunStatus.QUEUED, reason="external_reconciled")
            return self.execute_run(run.id)

        step = self.repository.get_step(run.id, call.operation)
        attempt = next(
            (
                item
                for item in self.repository.get_attempts(run.id)
                if step is not None
                and item.step_id == step.step_id
                and item.attempt_no == call.attempt_no
            ),
            None,
        )
        final_error = error_code or ErrorCode.EXTERNAL_RESULT_UNKNOWN.value
        if attempt is not None:
            self.repository.update_attempt(
                attempt.id,
                status="failed",
                error_type=final_error,
                error_message="provider reconciliation confirmed no successful result",
                finished_at=utcnow(),
            )
        if step is not None and step.status == StepStatus.UNKNOWN.value:
            self._set_step(step.id, StepStatus.FAILED, error_code=final_error, finished_at=utcnow())
        self.repository.update_run(
            run.id,
            error_code=final_error,
            error_message="provider reconciliation confirmed no successful result",
        )
        self.repository.create_event(
            run.id,
            "external_call.reconciled",
            {"external_call_id": call_id, "outcome": outcome},
            actor=actor,
        )
        if self._require_run(run.id).status == RunStatus.NEEDS_RECOVERY.value:
            self._set_run_status(run.id, RunStatus.FAILED, reason="external_reconciled_failure")
        return RuntimeResult(run.id, RunStatus.FAILED.value)

    def _commit_reconciled_external_result(self, call: Any, result: Any) -> None:
        step = self.repository.get_step(call.run_id, call.operation)
        if step is None:
            raise WorkflowStepError(
                ErrorCode.INVALID_INPUT, "external call references an unknown step"
            )
        attempt = next(
            (
                item
                for item in self.repository.get_attempts(call.run_id)
                if item.step_id == step.step_id and item.attempt_no == call.attempt_no
            ),
            None,
        )
        if attempt is None:
            raise WorkflowStepError(ErrorCode.PERSISTENCE_ERROR, "external call attempt is missing")
        if attempt.status == "succeeded":
            return
        if step.status == StepStatus.UNKNOWN.value:
            self._set_step(step.id, StepStatus.QUEUED, error_code=None)
            self._set_step(step.id, StepStatus.RUNNING, started_at=utcnow())
        run = self._require_run(call.run_id)
        context = dict(run.context_json or {})
        previous_step = self._previous_step(call.operation)
        artifact = self._create_artifact(
            run_id=call.run_id,
            artifact_type=call.operation,
            value=result,
            schema_version=f"{call.operation}.v1",
            parents=[context.get("step_artifacts", {}).get(previous_step)] if previous_step else [],
            metadata={"attempt_id": attempt.id, "reconciled": True},
        )
        context = self._apply_step_result(call.operation, result, context, call.run_id)
        context.setdefault("step_artifacts", {})[call.operation] = artifact.id
        self.repository.update_run(
            call.run_id,
            context_json=context,
            current_step=self._next_step(call.operation),
        )
        self.repository.update_attempt(
            attempt.id,
            status="succeeded",
            output_artifact_id=artifact.id,
            finished_at=utcnow(),
        )
        self._set_step(
            step.id,
            StepStatus.SUCCEEDED,
            output_artifact_id=artifact.id,
            finished_at=utcnow(),
            error_code=None,
        )
        self.repository.create_event(
            call.run_id,
            "step.succeeded",
            {"step": call.operation, "artifact_id": artifact.id, "reconciled": True},
            step_name=call.operation,
        )
        self._checkpoint(call.run_id, call.operation, context, [artifact.id])

    def _sync_provider_metadata(
        self, run_id: str, external_call_id: str | None, adapter: WorkflowAdapter
    ) -> None:
        if external_call_id is None:
            return
        provider = getattr(adapter, "model", adapter)
        metadata = getattr(provider, "last_call_metadata", None)
        if not isinstance(metadata, ProviderCallMetadata):
            return
        self.repository.update_external_call(
            external_call_id,
            provider_request_id=metadata.provider_request_id,
            session_id=metadata.session_id,
            nonce=metadata.nonce,
            generation=metadata.generation,
        )

    def pause(self, run_id: str) -> RuntimeResult:
        run = self._require_run(run_id)
        if run.status in {RunStatus.COMPLETED.value, RunStatus.CANCELLED.value}:
            return RuntimeResult(run_id, run.status)
        self._set_run_status(run_id, RunStatus.PAUSED, reason="operator_pause")
        return RuntimeResult(run_id, RunStatus.PAUSED.value)

    def resume(self, run_id: str) -> RuntimeResult:
        run = self._require_run(run_id)
        if run.status == RunStatus.WAITING_REVIEW.value:
            if self.repository.get_reviews(run_id, status="pending"):
                return RuntimeResult(run_id, run.status, paused_for_review=True)
            if self.repository.get_reviews(run_id, status="rejected") and not dict(
                run.context_json or {}
            ).get("selective_retry_active"):
                raise WorkflowStepError(
                    ErrorCode.REVIEW_REJECTED, "rejected scenes require selective retry"
                )
            self._finish_review_gate(run_id)
        self._call_adapter_context_hook(
            run_id, "resume", dict(self._require_run(run_id).context_json or {})
        )
        self.repository.create_event(
            run_id, "workflow.resumed", {"workflow": self.workflow_definition.name}
        )
        return self.execute_run(run_id)

    def cancel(self, run_id: str) -> RuntimeResult:
        run = self._require_run(run_id)
        if run.status in {RunStatus.COMPLETED.value, RunStatus.CANCELLED.value}:
            return RuntimeResult(run_id, run.status)
        self._set_run_status(run_id, RunStatus.CANCELLED, reason="operator_cancel")
        return RuntimeResult(run_id, RunStatus.CANCELLED.value)

    def recover(self, run_id: str) -> RuntimeResult:
        run = self._require_run(run_id)
        checkpoint = self.repository.latest_checkpoint(run_id)
        if checkpoint is None:
            raise WorkflowStepError(
                ErrorCode.PERSISTENCE_ERROR, "no checkpoint available for recovery"
            )
        context = self._call_adapter_context_hook(run_id, "recover", dict(checkpoint.snapshot_json))
        self.repository.update_run(
            run_id,
            context_json=context,
            current_step=checkpoint.step_name,
            error_code=None,
            error_message=None,
        )
        for step in self.repository.get_steps(run_id):
            if step.status == StepStatus.RUNNING.value:
                self.repository.update_step(step.id, status=StepStatus.PENDING.value)
        review_step = self.repository.get_step(run_id, self._review_step_name(run_id))
        if review_step and review_step.status == StepStatus.WAITING_REVIEW.value:
            # A process can stop immediately after the review task and run
            # status are durably written. Recovery must preserve that gate;
            # it must not transiently relabel the run as running and make an
            # approval attempt look like an illegal transition.
            self.repository.create_event(
                run_id,
                "run.recovered",
                {"checkpoint_id": checkpoint.id, "sequence_no": checkpoint.sequence_no},
            )
            return RuntimeResult(run_id, RunStatus.WAITING_REVIEW.value, paused_for_review=True)
        if run.status != RunStatus.NEEDS_RECOVERY.value:
            self._set_run_status(run_id, RunStatus.NEEDS_RECOVERY, reason="recovery_requested")
        self._set_run_status(run_id, RunStatus.QUEUED, reason="checkpoint_loaded")
        self.repository.create_event(
            run_id,
            "run.recovered",
            {"checkpoint_id": checkpoint.id, "sequence_no": checkpoint.sequence_no},
        )
        return self.execute_run(run_id)

    def _create_reviews_for_context(
        self, run_id: str, context: dict[str, Any], artifact_id: str
    ) -> None:
        existing_pending_or_approved = {
            (review.scene_id, review.status) for review in self.repository.get_reviews(run_id)
        }
        review_subjects = getattr(self._adapter_for_run(run_id), "review_subjects", None)
        subjects = (
            list(review_subjects(context))
            if callable(review_subjects)
            else [scene["scene_id"] for scene in context.get("scenes", [])]
        )
        for scene_id in subjects:
            if (scene_id, "approved") in existing_pending_or_approved:
                continue
            if any(
                review.scene_id == scene_id and review.status == "pending"
                for review in self.repository.get_reviews(run_id)
            ):
                continue
            self.repository.create_review(
                id=stable_id("review", run_id, scene_id, context.get("revision", 1)),
                run_id=run_id,
                scene_id=scene_id,
                artifact_id=artifact_id,
                status="pending",
                reviewer=None,
                comment=None,
            )
            self.repository.create_event(
                run_id, "review.created", {"scene_id": scene_id, "artifact_id": artifact_id}
            )

    def _finish_review_gate(self, run_id: str) -> None:
        wait_step = self.repository.get_step(run_id, self._review_step_name(run_id))
        if wait_step and wait_step.status == StepStatus.WAITING_REVIEW.value:
            self._set_step(wait_step.id, StepStatus.SUCCEEDED, finished_at=utcnow())
        self.repository.update_run(run_id, current_step=self._revision_step_name(run_id))
        self._set_run_status(run_id, RunStatus.QUEUED, reason="review_approved")

    def _apply_step_result(
        self, step_name: str, result: Any, context: dict[str, Any], run_id: str
    ) -> dict[str, Any]:
        context = dict(context)
        if step_name == "split_script":
            script_version_id = context.get("script_version_id")
            normalized_scenes: list[dict[str, Any]] = []
            evidence: list[dict[str, Any]] = []
            for scene in result:
                scene_model = Scene.model_validate(scene).model_copy(
                    update={"script_version_id": script_version_id}
                )
                scene = scene_model.model_dump(mode="json")
                # Evidence is a run-scoped projection of a confirmed scene.
                # Preview evidence IDs are never reused as durable run evidence.
                evidence_id = stable_id(
                    "evidence",
                    run_id,
                    context["script_id"],
                    scene["scene_id"],
                    scene["source_start"],
                    scene["source_end"],
                    content_hash(scene["source_text"]),
                )
                scene["evidence_ids"] = [evidence_id]
                normalized_scenes.append(scene)
                self.repository.create_scene(
                    id=stable_id("scene-record", script_version_id, scene["scene_id"]),
                    script_version_id=script_version_id,
                    scene_id=scene["scene_id"],
                    scene_no=scene["scene_no"],
                    title=scene["title"],
                    source_start=scene["source_start"],
                    source_end=scene["source_end"],
                    source_text=scene["source_text"],
                    content_hash=content_hash(scene["source_text"]),
                    schema_version=scene.get("schema_version", "scene.v1"),
                )
                source_start, source_end = scene["source_start"], scene["source_end"]
                for evidence_id in scene["evidence_ids"]:
                    entry = Evidence(
                        evidence_id=evidence_id,
                        script_id=context["script_id"],
                        script_version_id=script_version_id,
                        scene_id=scene["scene_id"],
                        source_start=source_start,
                        source_end=source_end,
                        source_text=scene["source_text"],
                        content_hash=content_hash(scene["source_text"]),
                    )
                    self.repository.create_evidence(
                        id=entry.evidence_id,
                        run_id=run_id,
                        script_id=entry.script_id,
                        script_version_id=entry.script_version_id,
                        scene_id=entry.scene_id,
                        source_start=entry.source_start,
                        source_end=entry.source_end,
                        source_text=entry.source_text,
                        content_hash=entry.content_hash,
                        schema_version=entry.schema_version,
                    )
                    evidence.append(entry.model_dump(mode="json"))
            context["scenes"] = normalized_scenes
            context["evidence"] = evidence
        elif step_name == "extract_facts":
            context["facts"] = [
                Fact.model_validate(item)
                .model_copy(update={"script_version_id": context.get("script_version_id")})
                .model_dump(mode="json")
                for item in result
            ]
        elif step_name == "generate_storyboard":
            context["shots"] = [
                Shot.model_validate(item)
                .model_copy(update={"script_version_id": context.get("script_version_id")})
                .model_dump(mode="json")
                for item in result
            ]
        elif step_name == "validate_storyboard":
            context["storyboard"] = result
        elif step_name == "revise_rejected_scenes":
            old_shots = {shot["scene_id"]: shot for shot in context.get("shots", [])}
            old_shots.update(
                {
                    shot["scene_id"]: Shot.model_validate(shot)
                    .model_copy(update={"script_version_id": context.get("script_version_id")})
                    .model_dump(mode="json")
                    for shot in result
                }
            )
            context["shots"] = list(old_shots.values())
        hook = getattr(self._adapter_for_run(run_id), "apply_step_result", None)
        if callable(hook):
            context = hook(step_name, result, context, run_id=run_id)
            if not isinstance(context, dict):
                raise TypeError("workflow adapter apply_step_result() must return a context dict")
        return context

    def _step_input_snapshot(self, step_name: str, context: dict[str, Any]) -> dict[str, Any]:
        snapshot_hook = getattr(
            self._adapter_for_run(context.get("run_id", "")), "step_input_snapshot", None
        )
        if callable(snapshot_hook):
            return dict(snapshot_hook(step_name, dict(context)))
        keys = {
            "prepare_input": ["script_id", "title", "script_text"],
            "split_script": ["script_id", "script_version_id", "script_text", "confirmed_scenes"],
            "build_source_index": ["script_version_id", "scenes"],
            "extract_facts": ["script_version_id", "script_text", "scenes"],
            "validate_facts": ["facts", "evidence"],
            "generate_storyboard": ["script_text", "scenes", "facts", "revision"],
            "validate_storyboard": ["shots", "scenes", "evidence", "revision"],
            "wait_for_human_review": ["storyboard", "revision"],
            "revise_rejected_scenes": [
                "script_text",
                "scenes",
                "facts",
                "rejected_scene_ids",
                "revision",
            ],
            "adopt_result": ["storyboard"],
            "export_artifacts": ["storyboard"],
        }.get(step_name)
        if keys is None:
            # Generic adapters can choose their own context shape. Hashing the
            # complete durable context gives them the same idempotency boundary.
            return dict(context)
        return {key: context.get(key) for key in keys}

    def _advance(
        self, run_id: str, step_name: str, context: dict[str, Any], artifact_id: str
    ) -> None:
        self.repository.update_run(run_id, current_step=self._next_step(step_name))

    def _checkpoint(
        self, run_id: str, step_name: str, context: dict[str, Any], artifact_ids: list[str]
    ) -> None:
        previous = self.repository.latest_checkpoint(run_id)
        self.repository.create_checkpoint(
            id=stable_id("checkpoint", run_id, (previous.sequence_no + 1 if previous else 1)),
            run_id=run_id,
            sequence_no=(previous.sequence_no + 1 if previous else 1),
            step_name=self._next_step(step_name) or step_name,
            snapshot_json=context,
            artifact_ids=artifact_ids,
        )

    def _create_artifact(
        self,
        *,
        run_id: str | None,
        artifact_type: str,
        value: Any,
        schema_version: str,
        parents: list[str | None],
        metadata: dict[str, Any],
    ) -> Any:
        clean_parents = [parent for parent in parents if parent]
        serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, default=str)
        artifact_id = stable_id(
            "artifact", run_id or "global", artifact_type, content_hash(value), *clean_parents
        )
        uri = self.artifacts.put(artifact_id, serialized)
        return self.repository.create_artifact(
            id=artifact_id,
            run_id=run_id,
            workflow_version_id=(self._require_run(run_id).workflow_version_id if run_id else None),
            script_version_id=(self._require_run(run_id).script_version_id if run_id else None),
            artifact_type=artifact_type,
            content_hash=content_hash(value),
            schema_version=schema_version,
            content_uri=uri,
            content=serialized,
            parent_artifact_ids=clean_parents,
            metadata_json=metadata,
        )

    def _set_run_status(self, run_id: str, target: RunStatus, *, reason: str) -> None:
        run = self._require_run(run_id)
        current = RunStatus(run.status)
        if current != target:
            try:
                assert_run_transition(current, target)
            except InvalidTransition:
                self.repository.create_event(
                    run_id,
                    "run.illegal_transition",
                    {"from": current.value, "to": target.value, "reason": reason},
                )
                raise
            self.repository.update_run(run_id, status=target.value)
            self.repository.create_event(
                run_id,
                "run.status_changed",
                {"from": current.value, "to": target.value, "reason": reason},
            )

    def _set_step(self, step_id: str, target: StepStatus, **fields: Any) -> None:
        step = (
            self.repository.get_step_by_id(step_id)
            if hasattr(self.repository, "get_step_by_id")
            else None
        )
        if step is None:
            with self.database.session() as session:
                step = session.get(StepExecutionModel, step_id)
        if step is None:
            raise KeyError(step_id)
        current = StepStatus(step.status)
        if current != target:
            try:
                assert_step_transition(current, target)
            except InvalidTransition:
                self.repository.create_event(
                    step.run_id,
                    "step.illegal_transition",
                    {"step": step.step_name, "from": current.value, "to": target.value},
                    step_name=step.step_name,
                )
                raise
        self.repository.update_step(step_id, status=target.value, **fields)
        self.repository.update_task_for_step(step.run_id, step_id, target.value)

    def _require_run(self, run_id: str) -> RunModel:
        run = self.repository.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")
        return run

    def _review(self, review_id: str):
        with self.database.session() as session:
            from .db import ReviewTaskModel

            review = session.get(ReviewTaskModel, review_id)
            if review is None:
                raise KeyError(f"review not found: {review_id}")
            return review

    def _next_step(self, step_name: str) -> str | None:
        try:
            index = self._step_names.index(step_name)
        except ValueError:
            return None
        return self._step_names[index + 1] if index + 1 < len(self._step_names) else None

    def _ordered_steps(
        self, run_id: str, *, selective_retry: bool = False
    ) -> list[StepExecutionModel]:
        adapter = self._adapter_for_run(run_id)
        retry_order = getattr(adapter, "selective_retry_order", None)
        step_names = (
            tuple(retry_order()) if selective_retry and callable(retry_order) else self._step_names
        )
        order = {name: index for index, name in enumerate(step_names)}
        if (
            selective_retry
            and not callable(retry_order)
            and "validate_storyboard" in order
            and "revise_rejected_scenes" in order
        ):
            # The declared workflow order remains stable for a first run. A
            # rejected-scene recovery pass must revise first, then validate the
            # new storyboard before opening the next review gate.
            order["revise_rejected_scenes"] = len(order)
            order["validate_storyboard"] = len(order) + 1
        return sorted(
            self.repository.get_steps(run_id), key=lambda step: order.get(step.step_name, 999)
        )

    def _previous_step(self, step_name: str) -> str | None:
        try:
            index = self._step_names.index(step_name)
        except ValueError:
            return None
        return self._step_names[index - 1] if index > 0 else None

    @staticmethod
    def _normalize(value: Any) -> Any:
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        if isinstance(value, list):
            return [WorkflowRuntime._normalize(item) for item in value]
        if isinstance(value, dict):
            return {key: WorkflowRuntime._normalize(item) for key, item in value.items()}
        return value

    def _call_adapter_context_hook(
        self, run_id: str, hook_name: str, context: dict[str, Any]
    ) -> dict[str, Any]:
        hook = getattr(self._adapter_for_run(run_id), hook_name)
        result = hook(dict(context))
        if not isinstance(result, dict):
            raise TypeError(f"workflow adapter {hook_name}() must return a context dict")
        self.repository.update_run(run_id, context_json=result)
        return result

    def _review_step_name(self, run_id: str) -> str:
        hook = getattr(self._adapter_for_run(run_id), "review_step_name", None)
        return str(hook()) if callable(hook) else "wait_for_human_review"

    def _review_trigger_step_name(self, run_id: str) -> str:
        hook = getattr(self._adapter_for_run(run_id), "review_trigger_step_name", None)
        return str(hook()) if callable(hook) else "validate_storyboard"

    def _revision_step_name(self, run_id: str) -> str:
        hook = getattr(self._adapter_for_run(run_id), "revision_step_name", None)
        return str(hook()) if callable(hook) else "revise_rejected_scenes"

    def _adapter_for_run(self, run_id: str) -> WorkflowAdapter:
        adapter = self._run_adapters.get(run_id)
        if adapter is not None:
            return adapter
        # A new process uses its explicitly configured provider. The optional
        # FakeModel mode is request-scoped and is not silently re-applied during
        # a later retry or recovery command.
        return self.adapter
