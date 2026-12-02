from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_platform.domain import ErrorCode, RunStatus, WorkflowStepError
from agent_platform.exporter import write_json
from agent_platform.providers import FakeModel
from agent_platform.runtime import SimulatedInterruption, WorkflowRuntime
from agent_platform.schemas import Scene
from agent_platform.workflows.script_to_storyboard import ScriptToStoryboardAdapter

SCRIPT = """SCENE 1: Studio
角色：Lina；场景：Studio；道具：Ticket。
Lina holds the ticket and whispers: I will try again.

SCENE 2: Street
角色：Lina；场景：Street；道具：Umbrella。
She walks into the rain.

SCENE 3: Door
角色：Lina；场景：Door；道具：Key。
Lina opens the door.
"""


def _runtime(tmp_path: Path, name: str = "o3", model: FakeModel | None = None) -> WorkflowRuntime:
    from agent_platform.config import Settings
    from agent_platform.db import Database

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / f'{name}.db'}",
        artifact_dir=tmp_path / f"{name}-artifacts",
    )
    return WorkflowRuntime(
        database=Database(settings), settings=settings, model=model or FakeModel()
    )


def _confirmed_runtime(
    tmp_path: Path, name: str = "o3", model: FakeModel | None = None
) -> tuple[WorkflowRuntime, str]:
    runtime = _runtime(tmp_path, name, model)
    preview = runtime.preview_script(
        project_id=f"{name}-project",
        workspace_id="o3-workspace",
        project_name=None,
        script_id=f"{name}-script",
        title="O3 acceptance script",
        text=SCRIPT,
    )
    version = runtime.confirm_script_preview(preview.id)
    return runtime, version.id


def test_o3_main_flow_uses_confirmed_version_and_exports_after_review(tmp_path: Path) -> None:
    runtime, script_version_id = _confirmed_runtime(tmp_path)

    result = runtime.create_run(
        project_id="o3-project",
        script_version_id=script_version_id,
    )

    assert result.status == RunStatus.WAITING_REVIEW.value
    run = runtime.repository.get_run(result.run_id)
    assert run is not None
    assert run.script_version_id == script_version_id
    assert (
        runtime.repository.get_step(result.run_id, "wait_for_human_review").status
        == "waiting_review"
    )

    context = run.context_json
    evidence_ids = {item["evidence_id"] for item in context["evidence"]}
    assert evidence_ids == {item.id for item in runtime.repository.get_evidence(result.run_id)}
    assert all(
        evidence_id in evidence_ids
        for fact in context["facts"]
        for evidence_id in fact["evidence_ids"]
    )
    assert all(
        evidence_id in evidence_ids
        for shot in context["shots"]
        for evidence_id in shot["evidence_ids"]
    )

    for review in runtime.repository.get_reviews(result.run_id):
        result = runtime.approve_review(review.id, "o3-reviewer", "approved")

    assert result.status == RunStatus.COMPLETED.value
    exported = next(
        item
        for item in runtime.repository.get_artifacts(result.run_id)
        if item.artifact_type == "export_artifacts"
    )
    assert json.loads(exported.content)["formats"] == ["json", "csv", "html"]


def test_o3_scene_retry_only_revises_rejected_scene_and_reuses_approved_results(
    tmp_path: Path,
) -> None:
    model = FakeModel()
    runtime, script_version_id = _confirmed_runtime(tmp_path, "retry", model)
    result = runtime.create_run(project_id="retry-project", script_version_id=script_version_id)
    reviews = runtime.repository.get_reviews(result.run_id)
    rejected_scene = reviews[1].scene_id
    approved_scene_ids = {reviews[0].scene_id, reviews[2].scene_id}
    initial_context = runtime.repository.get_run(result.run_id).context_json
    initial_shots = {shot["scene_id"]: shot for shot in initial_context["shots"]}
    initial_generated_artifact = runtime.repository.get_step(
        result.run_id, "generate_storyboard"
    ).output_artifact_id
    attempts_before = {
        item.step_id: item.id for item in runtime.repository.get_attempts(result.run_id)
    }

    runtime.reject_review(reviews[1].id, "o3-reviewer", "revise this scene")
    runtime.approve_review(reviews[0].id, "o3-reviewer")
    runtime.approve_review(reviews[2].id, "o3-reviewer")
    retried = runtime.retry(result.run_id, scene_ids=[rejected_scene])

    assert retried.status == RunStatus.WAITING_REVIEW.value
    assert [call["operation"] for call in model.calls].count("generate_storyboard") == 1
    revise_calls = [call for call in model.calls if call["operation"] == "revise_storyboard"]
    assert len(revise_calls) == 1
    assert revise_calls[0]["scene_ids"] == [rejected_scene]

    revised_context = runtime.repository.get_run(result.run_id).context_json
    revised_shots = {shot["scene_id"]: shot for shot in revised_context["shots"]}
    assert all(
        revised_shots[scene_id] == initial_shots[scene_id] for scene_id in approved_scene_ids
    )
    assert runtime.repository.get_step(result.run_id, "generate_storyboard").output_artifact_id == (
        initial_generated_artifact
    )
    attempts_after = runtime.repository.get_attempts(result.run_id)
    unchanged_attempts = {
        item.step_id: item.id for item in attempts_after if item.step_id in attempts_before
    }
    changed_step_ids = {
        runtime.repository.get_step(result.run_id, "revise_rejected_scenes").step_id,
        runtime.repository.get_step(result.run_id, "validate_storyboard").step_id,
    }
    assert all(
        unchanged_attempts[step_id] == attempt_id
        for step_id, attempt_id in attempts_before.items()
        if step_id not in changed_step_ids
    )

    pending = runtime.repository.get_reviews(result.run_id, status="pending")
    assert [item.scene_id for item in pending] == [rejected_scene]
    runtime.approve_review(pending[0].id, "o3-reviewer", "approved")
    assert runtime.repository.get_run(result.run_id).status == RunStatus.COMPLETED.value


def test_o3_recovery_resumes_from_checkpoint_without_losing_review_state(
    tmp_path: Path,
) -> None:
    runtime, script_version_id = _confirmed_runtime(tmp_path, "recovery")
    with pytest.raises(SimulatedInterruption):
        runtime.create_run(
            project_id="recovery-project",
            script_version_id=script_version_id,
            stop_after_step="wait_for_human_review",
        )

    run_id = runtime.repository.list_runs(project_id="recovery-project")[0].id
    attempts_before = runtime.repository.get_attempts(run_id)
    checkpoint = runtime.repository.latest_checkpoint(run_id)
    assert checkpoint is not None
    assert checkpoint.step_name == "revise_rejected_scenes"
    assert runtime.repository.get_reviews(run_id, status="pending")

    recovered = _runtime(tmp_path, "recovery", FakeModel())
    result = recovered.recover(run_id)

    assert result.status == RunStatus.WAITING_REVIEW.value
    assert len(recovered.repository.get_attempts(run_id)) == len(attempts_before)
    assert recovered.repository.get_evidence(run_id)
    assert recovered.repository.get_reviews(run_id, status="pending")
    assert any(
        event.event_type == "run.recovered" for event in recovered.repository.get_events(run_id)
    )

    for review in recovered.repository.get_reviews(run_id, status="pending"):
        result = recovered.approve_review(review.id, "o3-reviewer", "approved")
    assert result.status == RunStatus.COMPLETED.value


def test_o3_rejects_invalid_input_boundaries_and_cross_version_evidence() -> None:
    adapter = ScriptToStoryboardAdapter(FakeModel())
    scenes = [
        Scene(
            scene_id="scene-1",
            scene_no=1,
            title="One",
            source_start=0,
            source_end=5,
            source_text="one!!",
            evidence_ids=["e-1"],
        ),
        Scene(
            scene_id="scene-2",
            scene_no=2,
            title="Two",
            source_start=5,
            source_end=10,
            source_text="two!!",
            evidence_ids=["e-2"],
        ),
    ]
    shot = {
        "scene_id": "scene-1",
        "shot_id": "duplicate-shot",
        "shot_type": "wide",
        "duration_hint": "3s",
        "location": "One",
        "characters": ["A"],
        "action": "waits",
        "camera": "locked",
        "dialogue_or_voiceover": "",
        "visual_intent": "establish",
        "evidence_ids": ["e-1"],
    }
    second_shot = dict(shot, scene_id="scene-2")
    with pytest.raises(WorkflowStepError) as duplicate_error:
        adapter.execute_step(
            "validate_storyboard",
            {
                "run_id": "run-1",
                "script_id": "script-1",
                "script_version_id": "version-2",
                "revision": 1,
                "scenes": [scene.model_dump(mode="json") for scene in scenes],
                "shots": [shot, second_shot],
                "evidence": [
                    {
                        "evidence_id": "e-1",
                        "script_id": "script-1",
                        "script_version_id": "version-2",
                        "scene_id": "scene-1",
                        "source_start": 0,
                        "source_end": 5,
                        "source_text": "one!!",
                        "content_hash": "ignored-by-adapter-test",
                    },
                    {
                        "evidence_id": "e-2",
                        "script_id": "script-1",
                        "script_version_id": "version-1",
                        "scene_id": "scene-2",
                        "source_start": 5,
                        "source_end": 10,
                        "source_text": "two!!",
                        "content_hash": "ignored-by-adapter-test",
                    },
                ],
            },
        )
    assert duplicate_error.value.code in {
        ErrorCode.SCHEMA_VALIDATION_FAILED,
        ErrorCode.EVIDENCE_MISSING,
    }

    with pytest.raises(WorkflowStepError) as version_error:
        adapter.execute_step(
            "validate_storyboard",
            {
                "run_id": "run-1",
                "script_id": "script-1",
                "script_version_id": "version-2",
                "revision": 1,
                "scenes": [scene.model_dump(mode="json") for scene in scenes],
                "shots": [shot, dict(second_shot, shot_id="shot-2")],
                "evidence": [
                    {
                        "evidence_id": "e-1",
                        "script_id": "script-1",
                        "script_version_id": "version-2",
                        "scene_id": "scene-1",
                        "source_start": 0,
                        "source_end": 5,
                        "source_text": "one!!",
                        "content_hash": "ignored-by-adapter-test",
                    },
                    {
                        "evidence_id": "e-2",
                        "script_id": "script-1",
                        "script_version_id": "version-1",
                        "scene_id": "scene-2",
                        "source_start": 5,
                        "source_end": 10,
                        "source_text": "two!!",
                        "content_hash": "ignored-by-adapter-test",
                    },
                ],
            },
        )
    assert version_error.value.code == ErrorCode.EVIDENCE_MISSING


def test_o3_run_requires_confirmed_version_with_persisted_scenes(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path, "input-boundaries")
    runtime.repository.ensure_project("input-project", "o3-workspace")
    runtime.repository.ensure_project("other-project", "o3-workspace")
    draft = runtime.repository.create_script_version(
        script_version_id="draft-version",
        project_id="input-project",
        script_id="input-script",
        title="Draft",
        content=SCRIPT,
        parser_version="deterministic.v1",
    )

    with pytest.raises(WorkflowStepError, match="confirmed"):
        runtime.create_run(project_id="input-project", script_version_id=draft.id)

    preview = runtime.preview_script(
        project_id="input-project",
        workspace_id="o3-workspace",
        project_name=None,
        script_id="input-script",
        title="Confirmed",
        text=SCRIPT,
    )
    confirmed = runtime.confirm_script_preview(preview.id)
    with pytest.raises(WorkflowStepError, match="does not belong"):
        runtime.create_run(project_id="other-project", script_version_id=confirmed.id)

    empty = runtime.repository.create_script_version(
        script_version_id="confirmed-without-scenes",
        project_id="input-project",
        script_id="empty-script",
        title="Empty scene contract",
        content=SCRIPT,
        parser_version="deterministic.v1",
        status="confirmed",
    )
    with pytest.raises(WorkflowStepError, match="no persisted scenes"):
        runtime.create_run(project_id="input-project", script_version_id=empty.id)


def test_o3_external_export_requires_completed_run(tmp_path: Path) -> None:
    runtime, script_version_id = _confirmed_runtime(tmp_path, "export")
    result = runtime.create_run(project_id="export-project", script_version_id=script_version_id)
    output = tmp_path / "not-ready.json"

    with pytest.raises(WorkflowStepError) as error:
        write_json(runtime.repository, result.run_id, output)

    assert error.value.code == ErrorCode.INVALID_INPUT
    assert not output.exists()
