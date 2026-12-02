from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .domain import ContractViolation, WorkflowStepError
from .exporter import run_payload, write_csv, write_delivery_package, write_html, write_json
from .runtime import WorkflowRuntime
from .schemas import SceneBoundaryPatch
from .security import AuthorizationDenied, Principal


def _emit(value: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(value, ensure_ascii=False, indent=2, default=str))
    elif isinstance(value, dict):
        for key, item in value.items():
            print(f"{key}={item}")
    else:
        print(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-platform", description="Agent Workflow Platform control-plane CLI"
    )
    parser.add_argument("--json", action="store_true", help="stable JSON output")
    parser.add_argument("--token", help="Bearer API token when AUTH_ENABLED=true")
    sub = parser.add_subparsers(dest="group", required=True)

    run = sub.add_parser("run")
    run_sub = run.add_subparsers(dest="action", required=True)
    create = run_sub.add_parser("create")
    create.add_argument("--project-id", required=True)
    create.add_argument("--script-version-id", required=True)
    create.add_argument(
        "--model-mode",
        choices=["success", "invalid_output", "timeout", "model_error", "unknown"],
        default="success",
    )
    for name in ["show", "pause", "resume", "cancel"]:
        cmd = run_sub.add_parser(name)
        cmd.add_argument("--run-id", required=True)
    retry = run_sub.add_parser("retry")
    retry.add_argument("--run-id", required=True)
    retry.add_argument("--step-name")
    retry.add_argument("--scene-id", action="append", default=[])
    list_cmd = run_sub.add_parser("list")
    list_cmd.add_argument("--project-id")

    external = sub.add_parser("external-call")
    external_sub = external.add_subparsers(dest="action", required=True)
    reconcile = external_sub.add_parser("reconcile")
    reconcile.add_argument("--external-call-id", required=True)
    reconcile.add_argument("--outcome", choices=["succeeded", "failed", "abandoned"], required=True)
    reconcile.add_argument("--provider-request-id")
    reconcile.add_argument("--session-id")
    reconcile.add_argument("--nonce", required=True)
    reconcile.add_argument("--generation", type=int, default=1)
    reconcile.add_argument("--result-json", type=Path)
    reconcile.add_argument("--error-code")
    reconcile.add_argument("--actor", default="operator")

    script = sub.add_parser("script")
    script_sub = script.add_subparsers(dest="action", required=True)
    preview = script_sub.add_parser("preview")
    preview.add_argument("--project-id", required=True)
    preview.add_argument("--workspace-id", default="default-workspace")
    preview.add_argument("--script")
    preview.add_argument("--script-file", type=Path)
    preview.add_argument("--script-id", default="script-1")
    preview.add_argument("--title", default="Untitled")
    preview_show = script_sub.add_parser("preview-show")
    preview_show.add_argument("--preview-id", required=True)
    scene_update = script_sub.add_parser("scene-update")
    scene_update.add_argument("--preview-id", required=True)
    scene_update.add_argument("--scene-id", required=True)
    scene_update.add_argument("--source-start", type=int, required=True)
    scene_update.add_argument("--source-end", type=int, required=True)
    scene_update.add_argument("--title")
    confirm = script_sub.add_parser("confirm")
    confirm.add_argument("--preview-id", required=True)
    version_show = script_sub.add_parser("version-show")
    version_show.add_argument("--script-version-id", required=True)
    compare = script_sub.add_parser("compare")
    compare.add_argument("--script-version-id", required=True)
    compare.add_argument("--other-version-id", required=True)
    rollback = script_sub.add_parser("rollback")
    rollback.add_argument("--script-version-id", required=True)
    rollback.add_argument("--title")

    review = sub.add_parser("review")
    review_sub = review.add_subparsers(dest="action", required=True)
    review_list = review_sub.add_parser("list")
    review_list.add_argument("--run-id", required=True)
    for name in ["approve", "reject"]:
        cmd = review_sub.add_parser(name)
        cmd.add_argument("--review-id", required=True)
        cmd.add_argument("--reviewer", required=True)
        cmd.add_argument("--comment", default="")

    workflow = sub.add_parser("workflow")
    workflow_sub = workflow.add_subparsers(dest="action", required=True)
    workflow_sub.add_parser("list")
    describe = workflow_sub.add_parser("describe")
    describe.add_argument("--name", default="script-to-storyboard")
    publish = workflow_sub.add_parser("publish")
    publish.add_argument("--name", required=True)
    publish.add_argument("--version", required=True)
    publish.add_argument("--step", dest="step_names", action="append", required=True)
    publish.add_argument("--description", default="")

    export = sub.add_parser("export")
    export_sub = export.add_subparsers(dest="action", required=True)
    for name in ["json", "csv", "html", "package"]:
        cmd = export_sub.add_parser(name)
        cmd.add_argument("--run-id", required=True)
        cmd.add_argument("--output", required=True, type=Path)
    return parser


def _authorize_cli(
    runtime: WorkflowRuntime,
    token: str | None,
    permission: str,
    *,
    resource_type: str | None = None,
    resource_id: str | None = None,
    workspace_id: str | None = None,
) -> Principal | None:
    if not runtime.settings.auth_enabled:
        return None
    principal = runtime.security.authenticate(token or "")
    if principal is None:
        raise AuthorizationDenied("authentication required")
    if resource_type and resource_id:
        workspace_id = runtime.security.workspace_for(resource_type, resource_id)
        if workspace_id is None:
            raise AuthorizationDenied("resource not found", not_found=True)
    if workspace_id is not None:
        runtime.security.authorize(principal, workspace_id, permission)
    elif not runtime.security.has_any_permission(principal, permission):
        raise AuthorizationDenied("permission denied")
    return principal


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    runtime = WorkflowRuntime()
    as_json = args.json
    try:
        if args.group == "workflow":
            if args.action == "list":
                _authorize_cli(runtime, args.token, "workflow.read")
                definition = runtime.workflow_definition
                _emit(
                    {"items": [{"name": definition.name, "version": definition.version}]}, as_json
                )
            elif args.action == "describe":
                _authorize_cli(runtime, args.token, "workflow.read")
                definition = runtime.workflow_definition
                _emit(
                    {
                        "name": definition.name,
                        "version": definition.version,
                        "description": definition.description,
                        "steps": [step.__dict__ for step in definition.steps],
                    },
                    as_json,
                )
            else:
                _authorize_cli(runtime, args.token, "workflow.publish")
                version = runtime.repository.publish_workflow_version(
                    workflow_name=args.name,
                    version=args.version,
                    step_names=args.step_names,
                    description=args.description,
                )
                _emit(runtime.repository.serialize_model(version), as_json)
            return 0
        if args.group == "script":
            if args.action == "preview":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.write",
                    workspace_id=args.workspace_id,
                )
                script_text = args.script
                if args.script_file:
                    script_text = args.script_file.read_text(encoding="utf-8")
                if not script_text:
                    raise ValueError("one of --script or --script-file is required")
                preview = runtime.preview_script(
                    project_id=args.project_id,
                    workspace_id=args.workspace_id,
                    project_name=None,
                    script_id=args.script_id,
                    title=args.title,
                    text=script_text,
                )
                _emit(
                    runtime.script_processing.preview_response(preview).model_dump(mode="json"),
                    as_json,
                )
            elif args.action == "preview-show":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.read",
                    resource_type="preview",
                    resource_id=args.preview_id,
                )
                preview = runtime.script_processing.get_preview(args.preview_id)
                _emit(
                    runtime.script_processing.preview_response(preview).model_dump(mode="json"),
                    as_json,
                )
            elif args.action == "scene-update":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.write",
                    resource_type="preview",
                    resource_id=args.preview_id,
                )
                preview = runtime.update_preview_scene(
                    args.preview_id,
                    args.scene_id,
                    SceneBoundaryPatch(
                        source_start=args.source_start,
                        source_end=args.source_end,
                        title=args.title,
                    ),
                )
                _emit(
                    runtime.script_processing.preview_response(preview).model_dump(mode="json"),
                    as_json,
                )
            elif args.action == "confirm":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.write",
                    resource_type="preview",
                    resource_id=args.preview_id,
                )
                version = runtime.confirm_script_preview(args.preview_id)
                _emit(
                    {
                        **runtime.repository.serialize_model(version),
                        "scenes": [
                            runtime.repository.serialize_model(scene)
                            for scene in runtime.repository.get_scenes(version.id)
                        ],
                    },
                    as_json,
                )
            elif args.action == "version-show":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.read",
                    resource_type="script_version",
                    resource_id=args.script_version_id,
                )
                version = runtime.get_script_version(args.script_version_id)
                _emit(
                    {
                        **runtime.repository.serialize_model(version),
                        "scenes": [
                            runtime.repository.serialize_model(scene)
                            for scene in runtime.repository.get_scenes(version.id)
                        ],
                    },
                    as_json,
                )
            elif args.action == "compare":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.read",
                    resource_type="script_version",
                    resource_id=args.script_version_id,
                )
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.read",
                    resource_type="script_version",
                    resource_id=args.other_version_id,
                )
                _emit(
                    runtime.compare_script_versions(args.script_version_id, args.other_version_id),
                    as_json,
                )
            else:
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.write",
                    resource_type="script_version",
                    resource_id=args.script_version_id,
                )
                version = runtime.rollback_script_version(args.script_version_id, title=args.title)
                _emit(runtime.repository.serialize_model(version), as_json)
            return 0
        if args.group == "run":
            if args.action == "create":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.run",
                    resource_type="script_version",
                    resource_id=args.script_version_id,
                )
                result = runtime.create_run(
                    project_id=args.project_id,
                    script_version_id=args.script_version_id,
                    model_mode=args.model_mode,
                )
                _emit(
                    {
                        "run_id": result.run_id,
                        "status": result.status,
                        "paused_for_review": result.paused_for_review,
                    },
                    as_json,
                )
            elif args.action == "show":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.read",
                    resource_type="run",
                    resource_id=args.run_id,
                )
                _emit(run_payload(runtime.repository, args.run_id), as_json)
            elif args.action == "list":
                if args.project_id:
                    _authorize_cli(
                        runtime,
                        args.token,
                        "project.read",
                        resource_type="project",
                        resource_id=args.project_id,
                    )
                else:
                    _authorize_cli(runtime, args.token, "project.read")
                _emit(
                    {
                        "items": [
                            runtime.repository.serialize_model(run)
                            for run in runtime.repository.list_runs(project_id=args.project_id)
                        ]
                    },
                    as_json,
                )
            elif args.action == "pause":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.run",
                    resource_type="run",
                    resource_id=args.run_id,
                )
                result = runtime.pause(args.run_id)
                _emit(result.__dict__, as_json)
            elif args.action == "resume":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.run",
                    resource_type="run",
                    resource_id=args.run_id,
                )
                result = runtime.resume(args.run_id)
                _emit(result.__dict__, as_json)
            elif args.action == "cancel":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.run",
                    resource_type="run",
                    resource_id=args.run_id,
                )
                result = runtime.cancel(args.run_id)
                _emit(result.__dict__, as_json)
            elif args.action == "retry":
                _authorize_cli(
                    runtime,
                    args.token,
                    "project.run",
                    resource_type="run",
                    resource_id=args.run_id,
                )
                result = runtime.retry(
                    args.run_id, step_name=args.step_name, scene_ids=args.scene_id
                )
                _emit(result.__dict__, as_json)
            return 0
        if args.group == "external-call":
            call = runtime.repository.get_external_call(args.external_call_id)
            if call is None:
                raise KeyError(args.external_call_id)
            _authorize_cli(
                runtime,
                args.token,
                "project.run",
                resource_type="run",
                resource_id=call.run_id,
            )
            result_value = None
            if args.result_json:
                result_value = json.loads(args.result_json.read_text(encoding="utf-8"))
            result = runtime.reconcile_external_call(
                args.external_call_id,
                outcome=args.outcome,
                provider_request_id=args.provider_request_id,
                session_id=args.session_id,
                nonce=args.nonce,
                generation=args.generation,
                result=result_value,
                error_code=args.error_code,
                actor=args.actor,
            )
            _emit(result.__dict__, as_json)
            return 0
        if args.group == "review":
            if args.action == "list":
                _authorize_cli(
                    runtime,
                    args.token,
                    "review.read",
                    resource_type="run",
                    resource_id=args.run_id,
                )
                _emit(
                    {
                        "items": [
                            runtime.repository.serialize_model(item)
                            for item in runtime.repository.get_reviews(args.run_id)
                        ]
                    },
                    as_json,
                )
            elif args.action == "approve":
                principal = _authorize_cli(
                    runtime,
                    args.token,
                    "review.decide",
                    resource_type="review",
                    resource_id=args.review_id,
                )
                _emit(
                    runtime.approve_review(
                        args.review_id,
                        principal.user_id if principal else args.reviewer,
                        args.comment,
                    ).__dict__,
                    as_json,
                )
            else:
                principal = _authorize_cli(
                    runtime,
                    args.token,
                    "review.decide",
                    resource_type="review",
                    resource_id=args.review_id,
                )
                _emit(
                    runtime.reject_review(
                        args.review_id,
                        principal.user_id if principal else args.reviewer,
                        args.comment,
                    ).__dict__,
                    as_json,
                )
            return 0
        if args.group == "export":
            _authorize_cli(
                runtime,
                args.token,
                "project.export",
                resource_type="run",
                resource_id=args.run_id,
            )
            if args.action == "json":
                output = write_json(runtime.repository, args.run_id, args.output)
            elif args.action == "csv":
                output = write_csv(runtime.repository, args.run_id, args.output)
            elif args.action == "html":
                output = write_html(runtime.repository, args.run_id, args.output)
            else:
                output = write_delivery_package(runtime.repository, args.run_id, args.output)
            _emit({"status": "succeeded", "output": str(output)}, as_json)
            return 0
    except WorkflowStepError as exc:
        _emit(
            {
                "status": "failed",
                "error": {
                    "code": exc.code.value,
                    "message": str(exc),
                    "retryable": exc.retriable,
                    "result_unknown": exc.code.value == "external_result_unknown",
                },
            },
            True,
        )
        return 1
    except ContractViolation as exc:
        _emit(
            {
                "status": "failed",
                "error": {
                    "code": "contract_violation",
                    "message": str(exc),
                    "retryable": False,
                    "result_unknown": False,
                },
            },
            True,
        )
        return 1
    except AuthorizationDenied as exc:
        _emit(
            {
                "status": "failed",
                "error": {
                    "code": "not_found" if exc.not_found else "forbidden",
                    "message": "resource not found" if exc.not_found else "permission denied",
                },
            },
            True,
        )
        return 1
    except Exception as exc:
        _emit(
            {"status": "failed", "error": {"type": type(exc).__name__, "message": str(exc)}}, True
        )
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
