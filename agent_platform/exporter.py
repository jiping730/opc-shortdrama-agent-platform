from __future__ import annotations

import csv
import hashlib
import html
import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from .domain import ErrorCode, WorkflowStepError, utcnow
from .repository import Repository


def run_payload(repository: Repository, run_id: str) -> dict[str, Any]:
    run = repository.get_run(run_id)
    if run is None:
        raise KeyError(run_id)
    return {
        "run": repository.serialize_model(run),
        "steps": [repository.serialize_model(item) for item in repository.get_steps(run_id)],
        "attempts": [repository.serialize_model(item) for item in repository.get_attempts(run_id)],
        "checkpoints": [
            repository.serialize_model(item) for item in _checkpoints(repository, run_id)
        ],
        "artifacts": [
            repository.serialize_model(item) for item in repository.get_artifacts(run_id)
        ],
        "evidence": [repository.serialize_model(item) for item in repository.get_evidence(run_id)],
        "reviews": [repository.serialize_model(item) for item in repository.get_reviews(run_id)],
        "external_calls": [
            repository.serialize_model(item) for item in repository.get_external_calls(run_id)
        ],
        "events": [repository.serialize_model(item) for item in repository.get_events(run_id)],
    }


def _checkpoints(repository: Repository, run_id: str) -> list[Any]:
    # The repository intentionally exposes only latest checkpoint to the runtime;
    # exports use a small read-only session for the full audit history.
    from sqlalchemy import select

    from .db import CheckpointModel

    with repository.db.session() as session:
        return list(
            session.execute(
                select(CheckpointModel)
                .where(CheckpointModel.run_id == run_id)
                .order_by(CheckpointModel.sequence_no)
            ).scalars()
        )


def _assert_exportable(repository: Repository, run_id: str) -> None:
    run = repository.get_run(run_id)
    if run is None:
        raise KeyError(run_id)
    if run.status != "completed":
        raise WorkflowStepError(
            ErrorCode.INVALID_INPUT,
            "run export requires a completed run; approve all review tasks first",
        )


def write_json(repository: Repository, run_id: str, output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_json(repository, run_id), encoding="utf-8")
    return output


def write_csv(repository: Repository, run_id: str, output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_csv(repository, run_id), encoding="utf-8")
    return output


def write_html(repository: Repository, run_id: str, output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_html(repository, run_id), encoding="utf-8")
    return output


def render_json(repository: Repository, run_id: str) -> str:
    _assert_exportable(repository, run_id)
    return json.dumps(run_payload(repository, run_id), ensure_ascii=False, indent=2, default=str)


def render_csv(repository: Repository, run_id: str) -> str:
    _assert_exportable(repository, run_id)
    payload = run_payload(repository, run_id)
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["kind", "id", "status", "step", "error_code", "created_at"])
    for step in payload["steps"]:
        writer.writerow(
            [
                "step",
                step.get("id"),
                step.get("status"),
                step.get("step_name"),
                step.get("error_code"),
                step.get("started_at"),
            ]
        )
    for review in payload["reviews"]:
        writer.writerow(
            [
                "review",
                review.get("id"),
                review.get("status"),
                review.get("scene_id"),
                "",
                review.get("created_at"),
            ]
        )
    for event in payload["events"]:
        writer.writerow(
            [
                "event",
                event.get("id"),
                event.get("event_type"),
                event.get("step_name"),
                "",
                event.get("created_at"),
            ]
        )
    return stream.getvalue()


def render_html(repository: Repository, run_id: str) -> str:
    _assert_exportable(repository, run_id)
    payload = run_payload(repository, run_id)
    run = payload["run"]
    rows = "".join(
        "<tr>"
        f"<td>{html.escape(str(step.get('step_name')))}</td>"
        f"<td>{html.escape(str(step.get('status')))}</td>"
        f"<td>{html.escape(str(step.get('error_code') or ''))}</td>"
        "</tr>"
        for step in payload["steps"]
    )
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Run {html.escape(run_id)}</title>
<style>
body {{ font: 14px system-ui; margin: 2rem; background: #0d1117; color: #e6edf3; }}
table {{ border-collapse: collapse; width: 100%; }}
td, th {{ border: 1px solid #30363d; padding: 0.5rem; text-align: left; }}
.ok {{ color: #3fb950; }}
</style>
</head>
<body>
<h1>Run {html.escape(run_id)}</h1>
<p>Status: <strong class="ok">{html.escape(str(run.get("status")))}</strong></p>
<p>Workflow version: {html.escape(str(run.get("workflow_version_id")))} ·
Input hash: {html.escape(str(run.get("input_hash")))}</p>
<h2>Step timeline</h2>
<table>
<thead><tr><th>Step</th><th>Status</th><th>Error</th></tr></thead>
<tbody>{rows}</tbody>
</table>
<h2>Audit counts</h2>
<p>Attempts {len(payload["attempts"])} · Artifacts {len(payload["artifacts"])} ·
Evidence {len(payload["evidence"])} · Reviews {len(payload["reviews"])} ·
Events {len(payload["events"])}</p>
</body>
</html>"""
    return document


def export_content(repository: Repository, run_id: str, format_name: str) -> tuple[str, str]:
    renderers = {
        "json": (render_json, "application/json"),
        "csv": (render_csv, "text/csv"),
        "html": (render_html, "text/html"),
    }
    try:
        renderer, media_type = renderers[format_name]
    except KeyError as exc:
        raise ValueError(f"unsupported export format: {format_name}") from exc
    return renderer(repository, run_id), media_type


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n").encode("utf-8")


def _storyboard(repository: Repository, run_id: str) -> dict[str, Any]:
    run = repository.get_run(run_id)
    if run is None:
        raise KeyError(run_id)
    storyboard = dict((run.context_json or {}).get("storyboard") or {})
    if not storyboard:
        raise WorkflowStepError(
            ErrorCode.INVALID_INPUT, "completed run does not contain a storyboard result"
        )
    return storyboard


def render_storyboard_csv(storyboard: dict[str, Any]) -> str:
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        [
            "scene_id",
            "shot_id",
            "shot_type",
            "duration_hint",
            "location",
            "characters",
            "action",
            "camera",
            "dialogue_or_voiceover",
            "visual_intent",
            "evidence_ids",
        ]
    )
    for shot in storyboard.get("shots", []):
        writer.writerow(
            [
                shot.get("scene_id", ""),
                shot.get("shot_id", ""),
                shot.get("shot_type", ""),
                shot.get("duration_hint", ""),
                shot.get("location", ""),
                ", ".join(shot.get("characters", [])),
                shot.get("action", ""),
                shot.get("camera", ""),
                shot.get("dialogue_or_voiceover", ""),
                shot.get("visual_intent", ""),
                ", ".join(shot.get("evidence_ids", [])),
            ]
        )
    return stream.getvalue()


def render_storyboard_html(storyboard: dict[str, Any], run_id: str) -> str:
    headers = [
        "Scene",
        "Shot",
        "Type",
        "Duration",
        "Location",
        "Characters",
        "Action",
        "Camera",
        "Dialogue / Voiceover",
        "Visual intent",
        "Evidence",
    ]
    rows = []
    for shot in storyboard.get("shots", []):
        values = [
            shot.get("scene_id", ""),
            shot.get("shot_id", ""),
            shot.get("shot_type", ""),
            shot.get("duration_hint", ""),
            shot.get("location", ""),
            ", ".join(shot.get("characters", [])),
            shot.get("action", ""),
            shot.get("camera", ""),
            shot.get("dialogue_or_voiceover", ""),
            shot.get("visual_intent", ""),
            ", ".join(shot.get("evidence_ids", [])),
        ]
        rows.append(
            "<tr>" + "".join(f"<td>{html.escape(str(value))}</td>" for value in values) + "</tr>"
        )
    header_html = "".join(f"<th>{html.escape(header)}</th>" for header in headers)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Storyboard {html.escape(run_id)}</title>
<style>body {{ font: 14px system-ui; margin: 2rem; }} table {{ border-collapse: collapse;
width: 100%; }}
td, th {{ border: 1px solid #c8ccd1; padding: .45rem; text-align: left; vertical-align: top; }}
th {{ background: #f1f3f5; }}</style></head>
<body><h1>Storyboard {html.escape(run_id)}</h1>
<p>Revision {html.escape(str(storyboard.get("revision", "")))} ·
{len(storyboard.get("shots", []))} shots</p>
<table><thead><tr>{header_html}</tr></thead><tbody>{"".join(rows)}</tbody></table>
</body></html>"""


def render_delivery_package(repository: Repository, run_id: str) -> bytes:
    """Build a self-contained, hash-manifested delivery package in memory."""

    _assert_exportable(repository, run_id)
    run = repository.get_run(run_id)
    if run is None:
        raise KeyError(run_id)
    script_version = repository.get_script_version(run.script_version_id)
    if script_version is None:
        raise WorkflowStepError(ErrorCode.INVALID_INPUT, "run script version is unavailable")
    scenes = repository.get_scenes(script_version.id)
    storyboard = _storyboard(repository, run_id)
    payload = run_payload(repository, run_id)
    files: dict[str, bytes] = {
        "source.txt": script_version.content.encode("utf-8"),
        "script-version.json": _json_bytes(repository.serialize_model(script_version)),
        "scenes.json": _json_bytes([repository.serialize_model(scene) for scene in scenes]),
        "storyboard.json": _json_bytes(storyboard),
        "evidence.json": _json_bytes(payload["evidence"]),
        "reviews.json": _json_bytes(payload["reviews"]),
        "attempts.json": _json_bytes(payload["attempts"]),
        "events.json": _json_bytes(payload["events"]),
        "storyboard.csv": render_storyboard_csv(storyboard).encode("utf-8"),
        "storyboard.html": render_storyboard_html(storyboard, run_id).encode("utf-8"),
    }
    manifest = {
        "manifest_version": "delivery-package.v1",
        "run_id": run.id,
        "project_id": run.project_id,
        "workflow_version": run.workflow_version_id,
        "input_hash": run.input_hash,
        "generated_at": utcnow().isoformat(),
        "files": [
            {
                "path": path,
                "content_hash": hashlib.sha256(files[path]).hexdigest(),
                "size": len(files[path]),
            }
            for path in sorted(files)
        ],
    }
    output = io.BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", _json_bytes(manifest))
        for path in sorted(files):
            archive.writestr(path, files[path])
    return output.getvalue()


def write_delivery_package(repository: Repository, run_id: str, output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(render_delivery_package(repository, run_id))
    return output
