from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_platform.cli import main as cli_main
from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.domain import WorkflowStepError
from agent_platform.providers import FakeModel
from agent_platform.runtime import WorkflowRuntime
from agent_platform.schemas import PreviewScene, SceneBoundaryPatch
from agent_platform.script_processing.parser import DeterministicScriptParser
from agent_platform.script_processing.validation import validate_preview

SCRIPT = """SCENE 1: Room
A enters and opens the drawer.

SCENE 2: Hall
B waits by the door.
"""


def _runtime(tmp_path: Path) -> WorkflowRuntime:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'o2.db'}",
        artifact_dir=tmp_path / "artifacts",
    )
    return WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())


def test_preview_is_persisted_without_creating_a_run_and_scene_ids_are_stable(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    first = runtime.preview_script(
        project_id="o2-project",
        workspace_id="o2-workspace",
        project_name=None,
        script_id="script-o2",
        title="O2",
        text=SCRIPT,
    )
    repeat = runtime.preview_script(
        project_id="o2-project",
        workspace_id="o2-workspace",
        project_name=None,
        script_id="script-o2",
        title="O2",
        text=SCRIPT,
    )

    assert first.id == repeat.id
    assert runtime.repository.list_runs(project_id="o2-project") == []
    assert [scene["scene_id"] for scene in first.scenes_json] == [
        scene["scene_id"] for scene in repeat.scenes_json
    ]
    assert first.validation_json["valid"] is True
    for scene in first.scenes_json:
        assert SCRIPT[scene["source_start"] : scene["source_end"]] == scene["source_text"]


def test_boundary_edit_is_validated_and_confirmed_scene_is_consumed_by_run(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    preview = runtime.preview_script(
        project_id="boundary-project",
        workspace_id="o2-workspace",
        project_name=None,
        script_id="script-boundary",
        title="Boundary",
        text=SCRIPT,
    )
    first_scene = preview.scenes_json[0]
    second_scene = preview.scenes_json[1]
    edited_end = second_scene["source_start"] - 1
    edited = runtime.update_preview_scene(
        preview.id,
        first_scene["scene_id"],
        SceneBoundaryPatch(
            source_start=first_scene["source_start"],
            source_end=edited_end,
            title="Edited room",
        ),
    )
    version = runtime.confirm_script_preview(edited.id)
    assert version.status == "confirmed"
    confirmed_scene = runtime.repository.get_scenes(version.id)[0]
    assert confirmed_scene.title == "Edited room"
    assert confirmed_scene.source_end == edited_end

    result = runtime.create_run(project_id="boundary-project", script_version_id=version.id)
    assert result.status == "waiting_review"
    run = runtime.repository.get_run(result.run_id)
    assert run.context_json["scenes"][0]["source_end"] == edited_end
    assert run.context_json["scenes"][0]["title"] == "Edited room"


def test_invalid_scene_ranges_and_overlap_are_rejected() -> None:
    scenes = [
        PreviewScene(
            scene_id="scene-1",
            scene_no=1,
            title="One",
            source_start=0,
            source_end=5,
            source_text="abcde",
        ),
        PreviewScene(
            scene_id="scene-2",
            scene_no=2,
            title="Two",
            source_start=4,
            source_end=8,
            source_text="efgh",
        ),
    ]
    report = validate_preview(text="abcdefgh", scenes=scenes)
    assert report.valid is False
    assert any(issue.code == "overlapping_scenes" for issue in report.errors)

    with pytest.raises(ValueError):
        DeterministicScriptParser().parse(script_id="empty", text="  \n")


def test_draft_script_version_cannot_start_run_and_confirmed_version_is_immutable(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    runtime.repository.ensure_project("draft-project", "o2-workspace")
    draft = runtime.repository.create_script_version(
        script_version_id="draft-script-version",
        project_id="draft-project",
        script_id="draft-script",
        title="Draft",
        content=SCRIPT,
        parser_version="test.v1",
    )
    with pytest.raises(WorkflowStepError, match="confirmed"):
        runtime.create_run(project_id="draft-project", script_version_id=draft.id)

    preview = runtime.preview_script(
        project_id="draft-project",
        workspace_id="o2-workspace",
        project_name=None,
        script_id="draft-script",
        title="Confirmed",
        text=SCRIPT,
    )
    confirmed = runtime.confirm_script_preview(preview.id)
    assert confirmed.status == "confirmed"
    assert runtime.confirm_script_preview(preview.id).id == confirmed.id


def test_compare_and_rollback_create_new_version_without_overwriting_history(
    tmp_path: Path,
) -> None:
    runtime = _runtime(tmp_path)
    first_preview = runtime.preview_script(
        project_id="revision-project",
        workspace_id="o2-workspace",
        project_name=None,
        script_id="revision-script",
        title="First",
        text=SCRIPT,
    )
    first = runtime.confirm_script_preview(first_preview.id)
    second_text = SCRIPT.replace("B waits by the door.", "B runs away from the door.")
    second_preview = runtime.preview_script(
        project_id="revision-project",
        workspace_id="o2-workspace",
        project_name=None,
        script_id="revision-script",
        title="Second",
        text=second_text,
    )
    second = runtime.confirm_script_preview(second_preview.id)
    comparison = runtime.compare_script_versions(first.id, second.id)
    assert comparison["content_changed"] is True
    assert comparison["changed_scene_ids"]

    rollback = runtime.rollback_script_version(first.id, title="Rollback")
    assert rollback.id not in {first.id, second.id}
    assert rollback.version_no > second.version_no
    assert rollback.content == first.content
    assert runtime.repository.get_script_version(first.id).content == SCRIPT


def test_o2_api_preview_confirm_and_run_boundary(tmp_path: Path, monkeypatch) -> None:
    import agent_platform.api as api

    monkeypatch.setattr(api, "runtime", _runtime(tmp_path))
    client = TestClient(api.app)
    preview = client.post(
        "/api/v1/script-previews",
        json={"project_id": "api-o2", "script_id": "api-script", "text": SCRIPT},
    )
    assert preview.status_code == 200
    preview_id = preview.json()["preview_id"]
    assert client.get(f"/api/v1/script-previews/{preview_id}").status_code == 200
    confirmed = client.post(f"/api/v1/script-previews/{preview_id}/confirm")
    assert confirmed.status_code == 200
    version_id = confirmed.json()["script_version"]["id"]
    created = client.post(
        "/api/v1/runs",
        json={"project_id": "api-o2", "script_version_id": version_id},
    )
    assert created.status_code == 200
    assert (
        client.post(
            "/api/v1/runs",
            json={"project_id": "api-o2", "script_version_id": preview_id},
        ).status_code
        == 422
    )


def test_o2_cli_preview_confirm_and_run(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'cli-o2.db'}")
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "cli-artifacts"))
    assert (
        cli_main(["--json", "script", "preview", "--project-id", "cli-o2", "--script", SCRIPT]) == 0
    )
    preview = json.loads(capsys.readouterr().out)
    assert cli_main(["--json", "script", "confirm", "--preview-id", preview["preview_id"]]) == 0
    version = json.loads(capsys.readouterr().out)
    assert version["status"] == "confirmed"
    assert (
        cli_main(
            [
                "--json",
                "run",
                "create",
                "--project-id",
                "cli-o2",
                "--script-version-id",
                version["id"],
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "waiting_review"
