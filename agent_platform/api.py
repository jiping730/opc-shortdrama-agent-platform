from __future__ import annotations

import logging
import secrets
import time
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from .config import Settings
from .dashboard import dashboard_html
from .diffing import build_attempt_diff, build_review_diff
from .domain import ContractViolation, WorkflowStepError
from .exporter import export_content, render_delivery_package, run_payload
from .materials import MaterialsProjectionError, project_materials
from .observability import (
    AlertManager,
    AlertRule,
    LoggingAlertSink,
    PrometheusMetricsBackend,
    RuntimeMetrics,
    build_runtime_tracer,
)
from .runtime import WorkflowRuntime
from .schemas import (
    BatchReviewRequest,
    BootstrapRequest,
    ExternalCallReconcileRequest,
    RetryRequest,
    ReviewDecisionRequest,
    RollbackRequest,
    RunCreateRequest,
    SceneBoundaryPatch,
    ScriptPreviewRequest,
    SecretWriteRequest,
    TokenIssueRequest,
    WorkflowPublishRequest,
    WorkspaceMemberRequest,
)
from .security import AuthorizationDenied, Principal, SecurityService

logger = logging.getLogger(__name__)
api_settings = Settings.from_env()
metrics_backend = PrometheusMetricsBackend()
alert_sink = LoggingAlertSink(logger)
alert_manager = AlertManager(
    [
        AlertRule(
            "unknown-external-results",
            "external_calls.unknown",
            1,
            severity="critical",
            message="An external call has an unknown result and needs reconciliation.",
        ),
        AlertRule(
            "failed-steps",
            "steps.failed",
            5,
            severity="warning",
            message="The runtime has observed at least five failed steps.",
        ),
    ],
    sink=alert_sink,
)
metrics = RuntimeMetrics(
    backend=metrics_backend if api_settings.metrics_enabled else None,
    alert_manager=alert_manager,
)
tracer = build_runtime_tracer(api_settings)
runtime = WorkflowRuntime(settings=api_settings, metrics=metrics, tracer=tracer)
app = FastAPI(title="Agent Workflow Platform", version="0.1.0")
_rate_limit_state: dict[str, tuple[float, int]] = {}


def _security() -> SecurityService:
    service = getattr(runtime, "security", None)
    if service is None:
        service = SecurityService(runtime.database, settings=runtime.settings)
        runtime.security = service
    return service


def _auth_enabled() -> bool:
    return bool(runtime.settings.auth_enabled)


def _principal(request: Request) -> Principal | None:
    if not _auth_enabled():
        return None
    principal = getattr(request.state, "principal", None)
    if principal is None:
        raise HTTPException(status_code=401, detail={"code": "unauthorized"})
    return principal


def _authorize_workspace(request: Request, permission: str, workspace_id: str) -> Principal | None:
    principal = _principal(request)
    if principal is None:
        return None
    try:
        _security().authorize(principal, workspace_id, permission)
    except AuthorizationDenied as exc:
        if exc.not_found:
            raise HTTPException(status_code=404, detail="resource not found") from exc
        raise HTTPException(status_code=403, detail={"code": "forbidden"}) from exc
    return principal


def _authorize_resource(
    request: Request, permission: str, resource_type: str, resource_id: str
) -> Principal | None:
    principal = _principal(request)
    if principal is None:
        return None
    workspace_id = _security().workspace_for(resource_type, resource_id)
    if workspace_id is None:
        raise HTTPException(status_code=404, detail="resource not found")
    return _authorize_workspace(request, permission, workspace_id)


def _authorize_any(request: Request, permission: str) -> Principal | None:
    principal = _principal(request)
    if principal is None:
        return None
    if not _security().has_any_permission(principal, permission):
        raise HTTPException(status_code=403, detail={"code": "forbidden"})
    return principal


def _raise_security_http(exc: AuthorizationDenied) -> None:
    if exc.not_found:
        raise HTTPException(status_code=404, detail="resource not found") from exc
    raise HTTPException(status_code=403, detail={"code": "forbidden"}) from exc


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    request.state.principal = None
    if _auth_enabled():
        authorization = request.headers.get("authorization", "")
        if authorization.lower().startswith("bearer "):
            request.state.principal = _security().authenticate(authorization[7:].strip())
        length = request.headers.get("content-length")
        if length and int(length) > runtime.settings.max_request_bytes:
            return JSONResponse(status_code=413, content={"code": "request_too_large"})
        if request.url.path not in {"/health", "/metrics"}:
            now = time.monotonic()
            client_id = request.client.host if request.client else "unknown"
            window_start, count = _rate_limit_state.get(client_id, (now, 0))
            if now - window_start >= 60:
                window_start, count = now, 0
            count += 1
            _rate_limit_state[client_id] = (window_start, count)
            if count > runtime.settings.rate_limit_per_minute:
                return JSONResponse(status_code=429, content={"code": "rate_limited"})
    return await call_next(request)


def _run_summary(run: Any) -> dict[str, Any]:
    return runtime.repository.serialize_model(run)


def _external_call_error(external_call_id: str, exc: Exception) -> dict[str, Any]:
    call = runtime.repository.get_external_call(external_call_id)
    correlation_id = call.correlation_id if call is not None else None
    if isinstance(exc, WorkflowStepError):
        return {
            "code": exc.code.value,
            "message": str(exc),
            "retryable": exc.retriable,
            "result_unknown": exc.code.value == "external_result_unknown",
            "correlation_id": correlation_id,
            "details": [],
        }
    return {
        "code": "contract_violation",
        "message": str(exc),
        "retryable": False,
        "result_unknown": False,
        "correlation_id": correlation_id,
        "details": [],
    }


@app.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    return dashboard_html()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "agent-workflow-platform"}


@app.post("/api/v1/auth/bootstrap")
def bootstrap_auth(
    request: BootstrapRequest,
    bootstrap_token: str | None = Header(default=None, alias="X-Bootstrap-Token"),
) -> dict[str, Any]:
    configured = runtime.settings.auth_bootstrap_token
    if (
        not configured
        or not bootstrap_token
        or not secrets.compare_digest(configured, bootstrap_token)
    ):
        raise HTTPException(status_code=403, detail={"code": "bootstrap_denied"})
    service = _security()
    workspace = service.ensure_workspace(request.workspace_id, request.workspace_name)
    user = service.create_user(request.email, request.display_name)
    service.add_member(workspace.id, user.id, "admin")
    token = service.issue_token(user.id, "bootstrap-admin")
    service.audit(
        None,
        "auth.bootstrap",
        "workspace",
        workspace.id,
        {"user_id": user.id},
        workspace_id=workspace.id,
    )
    return {
        "user": {"id": user.id, "email": user.email, "display_name": user.display_name},
        "workspace_id": workspace.id,
        "token": token,
    }


@app.get("/api/v1/auth/me")
def auth_me(request: Request) -> dict[str, Any]:
    principal = _principal(request)
    if principal is None:
        return {"actor": {"id": "system", "type": "system"}, "auth_enabled": False}
    return {
        "actor": {
            "id": principal.user_id,
            "type": "user",
            "email": principal.email,
            "display_name": principal.display_name,
            "token_id": principal.token_id,
        },
        "auth_enabled": True,
    }


@app.get("/api/v1/audit-events")
def list_audit_events(
    request: Request, workspace_id: str | None = Query(default=None)
) -> dict[str, Any]:
    principal = _principal(request)
    if principal is None:
        return {"items": []}
    try:
        items = _security().list_audit_events(principal, workspace_id=workspace_id)
    except AuthorizationDenied as exc:
        _raise_security_http(exc)
    return {"items": items}


@app.post("/api/v1/auth/tokens")
def issue_token(request: Request, body: TokenIssueRequest) -> dict[str, Any]:
    _authorize_any(request, "token.manage")
    token = _security().issue_token(body.user_id, body.name, expires_in_hours=body.expires_in_hours)
    return {"token": token, "user_id": body.user_id, "name": body.name}


@app.post("/api/v1/workspaces/{workspace_id}/members")
def add_workspace_member(
    workspace_id: str, body: WorkspaceMemberRequest, request: Request
) -> dict[str, Any]:
    _authorize_workspace(request, "workspace.manage", workspace_id)
    member = _security().add_member(workspace_id, body.user_id, body.role)
    return {
        "member": {
            "id": member.id,
            "workspace_id": member.workspace_id,
            "user_id": member.user_id,
            "role": body.role,
        }
    }


@app.post("/api/v1/workspaces/{workspace_id}/secrets")
def put_workspace_secret(
    workspace_id: str, body: SecretWriteRequest, request: Request
) -> dict[str, Any]:
    principal = _principal(request)
    if principal is None:
        raise HTTPException(status_code=401, detail={"code": "unauthorized"})
    try:
        record = _security().put_secret(principal, workspace_id, body.name, body.value)
    except AuthorizationDenied as exc:
        _raise_security_http(exc)
    return {"name": record.name, "version": record.version, "key_version": record.key_version}


@app.post("/api/v1/workspaces/{workspace_id}/secrets/{name}/rotate")
def rotate_workspace_secret(
    workspace_id: str, name: str, body: SecretWriteRequest, request: Request
) -> dict[str, Any]:
    principal = _principal(request)
    if principal is None:
        raise HTTPException(status_code=401, detail={"code": "unauthorized"})
    if body.name != name:
        raise HTTPException(status_code=422, detail="secret name does not match path")
    try:
        record = _security().rotate_secret(principal, workspace_id, name, body.value)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="secret not found") from exc
    except AuthorizationDenied as exc:
        _raise_security_http(exc)
    return {"name": record.name, "version": record.version, "key_version": record.key_version}


@app.get("/api/v1/workspaces/{workspace_id}/secrets")
def list_workspace_secrets(workspace_id: str, request: Request) -> dict[str, Any]:
    principal = _principal(request)
    if principal is None:
        raise HTTPException(status_code=401, detail={"code": "unauthorized"})
    try:
        items = _security().list_secret_metadata(principal, workspace_id)
    except AuthorizationDenied as exc:
        _raise_security_http(exc)
    return {"items": items}


@app.get("/metrics", response_class=PlainTextResponse)
def metrics_endpoint() -> str:
    """Prometheus scrape endpoint; it contains no business payloads."""

    if not api_settings.metrics_enabled:
        return ""
    return metrics_backend.render()


@app.get("/api/v1/observability")
def observability_snapshot(request: Request) -> dict[str, Any]:
    _authorize_any(request, "audit.read")
    return metrics.snapshot()


@app.get("/api/v1/workflows")
def list_workflows(request: Request) -> dict[str, Any]:
    _authorize_any(request, "workflow.read")
    definition = runtime.workflow_definition
    return {
        "items": [
            {
                "name": definition.name,
                "version": definition.version,
                "description": definition.description,
                "steps": [step.__dict__ for step in definition.steps],
            }
        ]
    }


@app.get("/api/v1/workflows/{workflow_name}")
def describe_workflow(workflow_name: str, request: Request) -> dict[str, Any]:
    _authorize_any(request, "workflow.read")
    definition = runtime.workflow_definition
    if workflow_name != definition.name:
        raise HTTPException(404, "workflow not found")
    return {
        "name": definition.name,
        "version": definition.version,
        "description": definition.description,
        "steps": [step.__dict__ for step in definition.steps],
    }


@app.post("/api/v1/workflows/{workflow_name}/publish")
def publish_workflow(
    workflow_name: str, body: WorkflowPublishRequest, request: Request
) -> dict[str, Any]:
    principal = _authorize_any(request, "workflow.publish")
    try:
        version = runtime.repository.publish_workflow_version(
            workflow_name=workflow_name,
            version=body.version,
            step_names=body.step_names,
            description=body.description,
        )
    except ContractViolation as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if principal is not None:
        _security().audit(
            principal,
            "workflow.publish",
            "workflow_version",
            version.id,
            {"workflow_name": workflow_name, "version": body.version},
        )
    return {"workflow_version": runtime.repository.serialize_model(version)}


def _script_version_payload(script_version: Any) -> dict[str, Any]:
    payload = runtime.repository.serialize_model(script_version)
    payload["scenes"] = [
        runtime.repository.serialize_model(scene)
        for scene in runtime.repository.get_scenes(script_version.id)
    ]
    return payload


def _script_version_summary(script_version: Any) -> dict[str, Any]:
    payload = runtime.repository.serialize_model(script_version)
    payload.pop("content", None)
    return payload


def _run_source_payload(run_id: str) -> dict[str, Any]:
    run = runtime.repository.get_run(run_id)
    if run is None:
        raise KeyError(run_id)
    script_version = runtime.repository.get_script_version(run.script_version_id)
    if script_version is None:
        raise KeyError(run.script_version_id)
    source = script_version.content
    evidence = [
        runtime.repository.serialize_model(item) for item in runtime.repository.get_evidence(run_id)
    ]
    highlights = [
        {
            "evidence_id": item["id"],
            "scene_id": item.get("scene_id"),
            "source_start": item["source_start"],
            "source_end": item["source_end"],
            "source_text": item["source_text"],
            "label": f"{item.get('scene_id') or 'run'}:{item['id']}",
        }
        for item in evidence
    ]
    return {
        "run_id": run_id,
        "script_version": runtime.repository.serialize_model(script_version),
        "source": source,
        "source_hash": script_version.content_hash,
        "scenes": [
            runtime.repository.serialize_model(item)
            for item in runtime.repository.get_scenes(script_version.id)
        ],
        "evidence": evidence,
        "highlights": highlights,
    }


def _materials_source(run_id: str) -> dict[str, Any]:
    """Adapt persisted Run data to the read-only materials projector Contract."""

    run = runtime.repository.get_run(run_id)
    if run is None:
        raise KeyError(run_id)
    script_version = runtime.repository.get_script_version(run.script_version_id)
    if script_version is None:
        raise MaterialsProjectionError(
            "materials_projection_invalid", "Run is not bound to a ScriptVersion"
        )
    workflow_version = runtime.repository.get_workflow_version(run.workflow_version_id)
    if workflow_version is None:
        raise MaterialsProjectionError(
            "materials_projection_invalid", "Run is bound to an unknown WorkflowVersion"
        )

    context = dict(run.context_json or {})
    step_artifacts = context.get("step_artifacts")
    if not isinstance(step_artifacts, dict):
        raise MaterialsProjectionError(
            "materials_projection_not_ready", "Run has no persisted step artifacts"
        )
    artifact_ids: dict[str, str] = {}
    for source_name, step_name in (
        ("scene_index", "build_source_index"),
        ("facts", "validate_facts"),
        ("storyboard", "adopt_result"),
    ):
        artifact_id = step_artifacts.get(step_name)
        if not isinstance(artifact_id, str) or not artifact_id:
            raise MaterialsProjectionError(
                "materials_projection_not_ready",
                f"Run is missing the final {source_name} Artifact",
            )
        artifact_ids[source_name] = artifact_id

    persisted_artifacts = {
        artifact.id: artifact for artifact in runtime.repository.get_artifacts(run_id)
    }
    missing_artifacts = set(artifact_ids.values()) - set(persisted_artifacts)
    if missing_artifacts:
        raise MaterialsProjectionError(
            "artifact_lineage_invalid", "Materials source Artifact is not owned by this Run"
        )

    return {
        "run_id": run.id,
        "project_id": run.project_id,
        "script_version_id": script_version.id,
        "workflow_version": workflow_version.version,
        "status": run.status,
        "source_text": script_version.content,
        "source_hash": script_version.content_hash,
        "artifact_ids": artifact_ids,
        "artifact_run_ids": {artifact_id: run.id for artifact_id in artifact_ids.values()},
        "evidence": context.get("evidence", []),
        "scenes": context.get("scenes", []),
        "facts": context.get("facts", []),
        "shots": context.get("shots", []),
    }


def _project_payload(project_id: str) -> dict[str, Any]:
    project = runtime.repository.get_project(project_id)
    if project is None:
        raise KeyError(project_id)
    script_versions = runtime.repository.list_script_versions(project_id=project_id)
    runs = runtime.repository.list_runs(project_id=project_id)
    return {
        "project": runtime.repository.serialize_model(project),
        "script_versions": [_script_version_summary(item) for item in script_versions],
        "runs": [_run_summary(item) for item in runs],
        "summary": {
            "script_version_count": len(script_versions),
            "run_count": len(runs),
            "active_run_count": sum(
                item.status not in {"completed", "failed", "cancelled"} for item in runs
            ),
        },
    }


@app.get("/api/v1/projects")
def list_projects(
    request: Request, workspace_id: str | None = Query(default=None)
) -> dict[str, Any]:
    principal = _principal(request)
    if principal is not None and workspace_id:
        _authorize_workspace(request, "project.read", workspace_id)
    projects = runtime.repository.list_projects(workspace_id=workspace_id)
    if principal is not None and workspace_id is None:
        visible = _security().accessible_project_ids(principal, "project.read")
        projects = [item for item in projects if item.id in visible]
    items: list[dict[str, Any]] = []
    for project in projects:
        item = runtime.repository.serialize_model(project)
        item["script_version_count"] = len(
            runtime.repository.list_script_versions(project_id=project.id)
        )
        item["run_count"] = len(runtime.repository.list_runs(project_id=project.id))
        items.append(item)
    return {"items": items}


@app.get("/api/v1/projects/{project_id}")
def get_project(project_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.read", "project", project_id)
    try:
        return _project_payload(project_id)
    except KeyError as exc:
        raise HTTPException(404, "project not found") from exc


@app.post("/api/v1/script-previews")
def create_script_preview(request: ScriptPreviewRequest, http_request: Request) -> dict[str, Any]:
    _authorize_workspace(http_request, "project.write", request.workspace_id)
    try:
        preview = runtime.preview_script(
            project_id=request.project_id,
            workspace_id=request.workspace_id,
            project_name=request.project_name,
            script_id=request.script_id,
            title=request.title,
            text=request.text,
            parser_config=request.parser,
        )
        return runtime.script_processing.preview_response(preview).model_dump(mode="json")
    except (ContractViolation, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/script-previews/{preview_id}")
def get_script_preview(preview_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.read", "preview", preview_id)
    try:
        preview = runtime.script_processing.get_preview(preview_id)
        return runtime.script_processing.preview_response(preview).model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(404, "preview not found") from exc


@app.patch("/api/v1/script-previews/{preview_id}/scenes/{scene_id}")
def update_script_preview_scene(
    preview_id: str, scene_id: str, request: SceneBoundaryPatch, http_request: Request
) -> dict[str, Any]:
    _authorize_resource(http_request, "project.write", "preview", preview_id)
    try:
        preview = runtime.update_preview_scene(preview_id, scene_id, request)
        return runtime.script_processing.preview_response(preview).model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(404, "preview or scene not found") from exc
    except (ContractViolation, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/v1/script-previews/{preview_id}/confirm")
def confirm_script_preview(preview_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.write", "preview", preview_id)
    try:
        version = runtime.confirm_script_preview(preview_id)
        return {"script_version": _script_version_payload(version)}
    except KeyError as exc:
        raise HTTPException(404, "preview not found") from exc
    except (ContractViolation, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/script-versions/{script_version_id}")
def get_script_version(script_version_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.read", "script_version", script_version_id)
    try:
        return {
            "script_version": _script_version_payload(runtime.get_script_version(script_version_id))
        }
    except KeyError as exc:
        raise HTTPException(404, "script version not found") from exc


@app.get("/api/v1/script-versions/{script_version_id}/compare/{other_version_id}")
def compare_script_versions(
    script_version_id: str, other_version_id: str, request: Request
) -> dict[str, Any]:
    _authorize_resource(request, "project.read", "script_version", script_version_id)
    _authorize_resource(request, "project.read", "script_version", other_version_id)
    try:
        return runtime.compare_script_versions(script_version_id, other_version_id)
    except KeyError as exc:
        raise HTTPException(404, "script version not found") from exc
    except (ContractViolation, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/v1/script-versions/{script_version_id}/rollback")
def rollback_script_version(
    script_version_id: str, request: RollbackRequest, http_request: Request
) -> dict[str, Any]:
    _authorize_resource(http_request, "project.write", "script_version", script_version_id)
    try:
        version = runtime.rollback_script_version(script_version_id, title=request.title)
        return {"script_version": _script_version_payload(version)}
    except KeyError as exc:
        raise HTTPException(404, "script version not found") from exc
    except (ContractViolation, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/v1/runs")
def create_run(request: RunCreateRequest, http_request: Request) -> dict[str, Any]:
    if request.workflow != runtime.workflow_definition.name:
        raise HTTPException(400, "workflow is not registered")
    _authorize_resource(http_request, "project.run", "script_version", request.script_version_id)
    try:
        result = runtime.create_run(
            project_id=request.project_id,
            script_version_id=request.script_version_id,
            model_mode=request.model_mode,
            idempotency_key=request.idempotency_key,
        )
    except WorkflowStepError as exc:
        raise HTTPException(422, {"code": exc.code.value, "message": str(exc)}) from exc
    except ContractViolation as exc:
        raise HTTPException(422, {"code": "contract_violation", "message": str(exc)}) from exc
    return {
        "run_id": result.run_id,
        "status": result.status,
        "paused_for_review": result.paused_for_review,
    }


@app.get("/api/v1/runs")
def list_runs(request: Request, project_id: str | None = Query(default=None)) -> dict[str, Any]:
    principal = _principal(request)
    if principal is not None and project_id:
        _authorize_resource(request, "project.read", "project", project_id)
    if principal is not None and project_id is None:
        visible = _security().accessible_project_ids(principal, "project.read")
        return {
            "items": [
                _run_summary(run)
                for run in runtime.repository.list_runs()
                if run.project_id in visible
            ]
        }
    return {
        "items": [_run_summary(run) for run in runtime.repository.list_runs(project_id=project_id)]
    }


@app.get("/api/v1/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.read", "run", run_id)
    try:
        return run_payload(runtime.repository, run_id)
    except KeyError as exc:
        raise HTTPException(404, "run not found") from exc


@app.get("/api/v1/runs/{run_id}/source")
def run_source(run_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.read", "run", run_id)
    try:
        return _run_source_payload(run_id)
    except KeyError as exc:
        raise HTTPException(404, "run source not found") from exc


@app.get("/api/v1/runs/{run_id}/materials")
def run_materials(run_id: str, request: Request) -> dict[str, Any]:
    """Return a deterministic, read-only materials projection for a completed Run."""

    _authorize_resource(request, "project.read", "run", run_id)
    try:
        return project_materials(_materials_source(run_id)).model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(404, "run not found") from exc
    except MaterialsProjectionError as exc:
        status_code = 409 if exc.code == "materials_projection_not_ready" else 422
        raise HTTPException(status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@app.get("/api/v1/runs/{run_id}/attempt-diff")
def run_attempt_diff(
    run_id: str,
    request: Request,
    left_attempt_id: str | None = Query(default=None),
    right_attempt_id: str | None = Query(default=None),
    step_name: str | None = Query(default=None),
    scene_id: str | None = Query(default=None),
) -> dict[str, Any]:
    _authorize_resource(request, "project.read", "run", run_id)
    if runtime.repository.get_run(run_id) is None:
        raise HTTPException(404, "run not found")
    try:
        return build_attempt_diff(
            runtime.repository,
            run_id,
            left_attempt_id=left_attempt_id,
            right_attempt_id=right_attempt_id,
            step_name=step_name,
            scene_id=scene_id,
        )
    except KeyError as exc:
        raise HTTPException(404, "attempt not found") from exc
    except ValueError as exc:
        raise HTTPException(422, {"code": "attempt_diff_invalid", "message": str(exc)}) from exc


@app.get("/api/v1/runs/{run_id}/review-diff")
def run_review_diff(
    run_id: str,
    request: Request,
    scene_id: str | None = Query(default=None),
) -> dict[str, Any]:
    _authorize_resource(request, "review.read", "run", run_id)
    if runtime.repository.get_run(run_id) is None:
        raise HTTPException(404, "run not found")
    return build_review_diff(runtime.repository, run_id, scene_id=scene_id)


def _action(run_id: str, function: Any) -> dict[str, Any]:
    try:
        result = function(run_id)
        return {
            "run_id": result.run_id,
            "status": result.status,
            "paused_for_review": result.paused_for_review,
        }
    except KeyError as exc:
        raise HTTPException(404, "run not found") from exc
    except (WorkflowStepError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/v1/runs/{run_id}/pause")
def pause_run(run_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.run", "run", run_id)
    return _action(run_id, runtime.pause)


@app.post("/api/v1/runs/{run_id}/resume")
def resume_run(run_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.run", "run", run_id)
    return _action(run_id, runtime.resume)


@app.post("/api/v1/runs/{run_id}/cancel")
def cancel_run(run_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.run", "run", run_id)
    return _action(run_id, runtime.cancel)


@app.post("/api/v1/runs/{run_id}/retry")
def retry_run(run_id: str, request: RetryRequest, http_request: Request) -> dict[str, Any]:
    _authorize_resource(http_request, "project.run", "run", run_id)
    try:
        result = runtime.retry(run_id, step_name=request.step_name, scene_ids=request.scene_ids)
        return {
            "run_id": result.run_id,
            "status": result.status,
            "paused_for_review": result.paused_for_review,
        }
    except KeyError as exc:
        raise HTTPException(404, "run not found") from exc
    except (WorkflowStepError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/v1/external-calls/{external_call_id}")
def get_external_call(external_call_id: str, request: Request) -> dict[str, Any]:
    call = runtime.repository.get_external_call(external_call_id)
    if call is None:
        raise HTTPException(404, "external call not found")
    _authorize_resource(request, "project.read", "run", call.run_id)
    return {"external_call": runtime.repository.serialize_model(call)}


@app.post("/api/v1/external-calls/{external_call_id}/reconcile")
def reconcile_external_call(
    external_call_id: str, request: ExternalCallReconcileRequest, http_request: Request
) -> dict[str, Any]:
    call = runtime.repository.get_external_call(external_call_id)
    if call is None:
        raise HTTPException(404, "external call or run not found")
    _authorize_resource(http_request, "project.run", "run", call.run_id)
    try:
        result = runtime.reconcile_external_call(
            external_call_id,
            outcome=request.outcome,
            provider_request_id=request.provider_request_id,
            session_id=request.session_id,
            nonce=request.nonce,
            generation=request.generation,
            result=request.result,
            error_code=request.error_code,
            actor=request.actor,
        )
        return {
            "run_id": result.run_id,
            "status": result.status,
            "paused_for_review": result.paused_for_review,
        }
    except KeyError as exc:
        raise HTTPException(404, "external call or run not found") from exc
    except (ContractViolation, WorkflowStepError, ValueError) as exc:
        raise HTTPException(409, detail=_external_call_error(external_call_id, exc)) from exc


@app.get("/api/v1/runs/{run_id}/events")
def run_events(run_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "project.read", "run", run_id)
    if runtime.repository.get_run(run_id) is None:
        raise HTTPException(404, "run not found")
    return {
        "items": [
            runtime.repository.serialize_model(event)
            for event in runtime.repository.get_events(run_id)
        ]
    }


@app.get("/api/v1/runs/{run_id}/artifacts")
def run_artifacts(run_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "artifact.read", "run", run_id)
    if runtime.repository.get_run(run_id) is None:
        raise HTTPException(404, "run not found")
    return {
        "items": [
            runtime.repository.serialize_model(item)
            for item in runtime.repository.get_artifacts(run_id)
        ]
    }


@app.get("/api/v1/runs/{run_id}/export/{format_name}")
def export_run(run_id: str, format_name: str, request: Request) -> Response:
    _authorize_resource(request, "project.export", "run", run_id)
    try:
        content, media_type = export_content(runtime.repository, run_id, format_name)
    except KeyError as exc:
        raise HTTPException(404, "run not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except WorkflowStepError as exc:
        raise HTTPException(409, {"code": exc.code.value, "message": str(exc)}) from exc
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="run-{run_id}.{format_name}"'},
    )


@app.get("/api/v1/runs/{run_id}/delivery-package")
def delivery_package(run_id: str, request: Request) -> Response:
    _authorize_resource(request, "project.export", "run", run_id)
    try:
        content = render_delivery_package(runtime.repository, run_id)
    except KeyError as exc:
        raise HTTPException(404, "run not found") from exc
    except WorkflowStepError as exc:
        raise HTTPException(
            status_code=409, detail={"code": exc.code.value, "message": str(exc)}
        ) from exc
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="run-{run_id}-delivery.zip"'},
    )


@app.get("/api/v1/artifacts/{artifact_id}")
def get_artifact(artifact_id: str, request: Request) -> dict[str, Any]:
    artifact = runtime.repository.get_artifact(artifact_id)
    if artifact is None:
        raise HTTPException(404, "artifact not found")
    _authorize_resource(request, "artifact.read", "artifact", artifact_id)
    content = artifact.content
    if content is None:
        try:
            content = runtime.artifacts.get(artifact_id)
        except Exception as exc:
            raise HTTPException(502, "artifact content unavailable") from exc
    return {"artifact": runtime.repository.serialize_model(artifact), "content": content}


@app.get("/api/v1/runs/{run_id}/reviews")
def run_reviews(run_id: str, request: Request) -> dict[str, Any]:
    _authorize_resource(request, "review.read", "run", run_id)
    if runtime.repository.get_run(run_id) is None:
        raise HTTPException(404, "run not found")
    return {
        "items": [
            runtime.repository.serialize_model(item)
            for item in runtime.repository.get_reviews(run_id)
        ]
    }


@app.post("/api/v1/runs/{run_id}/reviews/batch")
def batch_review(run_id: str, body: BatchReviewRequest, http_request: Request) -> dict[str, Any]:
    principal = _authorize_resource(http_request, "review.decide", "run", run_id)
    run = runtime.repository.get_run(run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    review_by_id = {item.id: item for item in runtime.repository.get_reviews(run_id)}
    duplicate_ids = [
        review_id
        for review_id in {item.review_id for item in body.decisions}
        if sum(item.review_id == review_id for item in body.decisions) > 1
    ]
    if duplicate_ids:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_batch_review",
                "message": "a review may appear only once in a batch",
                "review_ids": sorted(duplicate_ids),
            },
        )
    missing = [item.review_id for item in body.decisions if item.review_id not in review_by_id]
    if missing:
        raise HTTPException(
            status_code=404,
            detail={"code": "review_not_found", "review_ids": missing},
        )
    not_pending = [
        item.review_id
        for item in body.decisions
        if review_by_id[item.review_id].status != "pending"
    ]
    if not_pending:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "review_not_pending",
                "review_ids": not_pending,
            },
        )
    reviewer = principal.user_id if principal is not None else body.reviewer
    items: list[dict[str, Any]] = []
    last_result: Any = None
    for decision in body.decisions:
        review = review_by_id[decision.review_id]
        try:
            if decision.decision == "approve":
                last_result = runtime.approve_review(decision.review_id, reviewer, decision.comment)
            else:
                last_result = runtime.reject_review(decision.review_id, reviewer, decision.comment)
        except (WorkflowStepError, ValueError) as exc:
            items.append(
                {
                    "review_id": decision.review_id,
                    "scene_id": review.scene_id,
                    "decision": decision.decision,
                    "status": "error",
                    "error": {"code": "review_decision_failed", "message": str(exc)},
                }
            )
            continue
        updated = next(
            item for item in runtime.repository.get_reviews(run_id) if item.id == decision.review_id
        )
        items.append(
            {
                "review_id": updated.id,
                "scene_id": updated.scene_id,
                "decision": decision.decision,
                "status": updated.status,
                "reviewer": updated.reviewer,
                "comment": updated.comment or "",
                "decided_at": updated.decided_at.isoformat() if updated.decided_at else None,
            }
        )
    current_run = runtime.repository.get_run(run_id)
    return {
        "run_id": run_id,
        "status": current_run.status if current_run is not None else last_result.status,
        "paused_for_review": current_run.status == "waiting_review"
        if current_run is not None
        else bool(last_result and last_result.paused_for_review),
        "items": items,
    }


@app.get("/api/v1/error-inbox")
def error_inbox(request: Request) -> dict[str, Any]:
    _authorize_any(request, "error.read")
    return {"items": runtime.repository.list_error_inbox()}


@app.post("/api/v1/reviews/{review_id}/approve")
def approve_review(
    review_id: str, request: ReviewDecisionRequest, http_request: Request
) -> dict[str, Any]:
    principal = _authorize_resource(http_request, "review.decide", "review", review_id)
    reviewer = principal.user_id if principal is not None else request.reviewer
    try:
        result = runtime.approve_review(review_id, reviewer, request.comment)
        return {
            "run_id": result.run_id,
            "status": result.status,
            "paused_for_review": result.paused_for_review,
        }
    except KeyError as exc:
        raise HTTPException(404, "review not found") from exc
    except (WorkflowStepError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/v1/reviews/{review_id}/reject")
def reject_review(
    review_id: str, request: ReviewDecisionRequest, http_request: Request
) -> dict[str, Any]:
    principal = _authorize_resource(http_request, "review.decide", "review", review_id)
    reviewer = principal.user_id if principal is not None else request.reviewer
    try:
        result = runtime.reject_review(review_id, reviewer, request.comment)
        return {
            "run_id": result.run_id,
            "status": result.status,
            "paused_for_review": result.paused_for_review,
        }
    except KeyError as exc:
        raise HTTPException(404, "review not found") from exc
    except (WorkflowStepError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc
