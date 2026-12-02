"""O8-L4 L4-2 C3-C5 tests for Runtime integration."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.domain import ErrorCode, RunStatus, WorkflowStepError
from agent_platform.providers import FakeModel
from agent_platform.runtime import SimulatedInterruption, WorkflowRuntime
from agent_platform.workflows.script_to_character_sheet import CharacterSheetAdapter

SCRIPT = """SCENE 1: Studio
角色：Lina；场景：Studio；道具：Ticket。
Lina holds a ticket and waits for the morning light.

SCENE 2: Street
角色：Lina；场景：Street；道具：Umbrella。
Lina crosses the wet street under an umbrella.
"""


def _settings(tmp_path: Path, name: str) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / f'{name}.db'}",
        artifact_dir=tmp_path / f"{name}-artifacts",
    )


def _completed_storyboard_runtime(tmp_path: Path) -> tuple[Settings, str, str]:
    settings = _settings(tmp_path, "storyboard-source")
    runtime = WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())
    source = runtime.create_legacy_run(project_id="o8-l4-source-project", script=SCRIPT)
    assert source.status == RunStatus.WAITING_REVIEW.value
    for review in runtime.repository.get_reviews(source.run_id):
        runtime.approve_review(review.id, "o8-l4-source-reviewer", "approved")
    source_run = runtime.repository.get_run(source.run_id)
    assert source_run is not None
    assert source_run.status == RunStatus.COMPLETED.value
    return settings, source.run_id, source_run.script_version_id


def _character_runtime(settings: Settings) -> WorkflowRuntime:
    return WorkflowRuntime(
        database=Database(settings),
        settings=settings,
        adapter=CharacterSheetAdapter(),
    )


def test_o8_l4_c3_character_run_uses_completed_source_and_durable_runtime(tmp_path: Path) -> None:
    settings, source_run_id, script_version_id = _completed_storyboard_runtime(tmp_path)
    runtime = _character_runtime(settings)

    result = runtime.create_character_sheet_run(
        project_id="o8-l4-source-project", source_run_id=source_run_id
    )

    assert result.status == RunStatus.WAITING_REVIEW.value
    run = runtime.repository.get_run(result.run_id)
    assert run is not None
    assert run.script_version_id == script_version_id
    assert runtime.registry.resolve("script-to-character-sheet", "1.0.0").register().name == (
        "script-to-character-sheet"
    )
    step_order = {
        step.name: index for index, step in enumerate(CharacterSheetAdapter.definition.steps)
    }
    assert [
        step.step_name
        for step in sorted(
            runtime.repository.get_steps(result.run_id), key=lambda item: step_order[item.step_name]
        )
    ] == [
        "prepare_source",
        "collect_character_facts",
        "build_character_sheet",
        "validate_character_sheet",
        "wait_for_character_review",
        "revise_rejected_characters",
        "adopt_character_sheet",
        "export_character_sheet",
    ]
    assert runtime.repository.get_reviews(result.run_id)
    assert all(
        review.scene_id.startswith("character_")
        for review in runtime.repository.get_reviews(result.run_id)
    )
    assert runtime.repository.get_attempts(result.run_id)
    assert runtime.repository.latest_checkpoint(result.run_id) is not None
    assert "characters" in (run.context_json or {})
    assert runtime.database.table_counts().get("characters") is None


def test_o8_l4_c4_checkpoint_recovery_and_idempotency_preserve_attempts(tmp_path: Path) -> None:
    settings, source_run_id, _ = _completed_storyboard_runtime(tmp_path)
    runtime = _character_runtime(settings)
    with pytest.raises(SimulatedInterruption):
        runtime.create_character_sheet_run(
            project_id="o8-l4-source-project",
            source_run_id=source_run_id,
            stop_after_step="build_character_sheet",
        )

    interrupted = next(
        run
        for run in runtime.repository.list_runs(project_id="o8-l4-source-project")
        if run.id != source_run_id
    )
    attempts_before = len(runtime.repository.get_attempts(interrupted.id))
    recovered = _character_runtime(settings)
    recovered_result = recovered.recover(interrupted.id)

    assert recovered_result.status == RunStatus.WAITING_REVIEW.value
    assert len(recovered.repository.get_attempts(interrupted.id)) > attempts_before
    assert recovered.repository.latest_checkpoint(interrupted.id).sequence_no >= 3

    for review in recovered.repository.get_reviews(interrupted.id):
        recovered.approve_review(review.id, "o8-l4-recovery-reviewer", "approved")
    assert recovered.repository.get_run(interrupted.id).status == RunStatus.COMPLETED.value
    attempts_after = len(recovered.repository.get_attempts(interrupted.id))
    repeated = recovered.create_character_sheet_run(
        project_id="o8-l4-source-project", source_run_id=source_run_id
    )
    assert repeated.run_id == interrupted.id
    assert len(recovered.repository.get_attempts(interrupted.id)) == attempts_after


def test_o8_l4_c5_rejected_character_only_creates_selective_revision_attempt(
    tmp_path: Path,
) -> None:
    settings, source_run_id, _ = _completed_storyboard_runtime(tmp_path)
    runtime = _character_runtime(settings)
    created = runtime.create_character_sheet_run(
        project_id="o8-l4-source-project", source_run_id=source_run_id
    )
    reviews = runtime.repository.get_reviews(created.run_id)
    rejected = reviews[0]
    for review in reviews[1:]:
        runtime.approve_review(review.id, "o8-l4-reviewer", "approved")
    runtime.reject_review(rejected.id, "o8-l4-reviewer", "revise this character")

    result = runtime.retry(created.run_id, scene_ids=[rejected.scene_id])

    assert result.status == RunStatus.WAITING_REVIEW.value
    pending = [
        review
        for review in runtime.repository.get_reviews(created.run_id)
        if review.status == "pending"
    ]
    assert [review.scene_id for review in pending] == [rejected.scene_id]
    revision_attempts = [
        attempt
        for attempt in runtime.repository.get_attempts(created.run_id)
        if runtime.repository.get_step_by_id(attempt.step_id).step_name
        == "revise_rejected_characters"
    ]
    assert len(revision_attempts) == 1
    assert revision_attempts[0].status == "succeeded"
    assert runtime.repository.get_run(created.run_id).context_json["rejected_character_ids"] == [
        rejected.scene_id
    ]

    runtime.approve_review(pending[0].id, "o8-l4-reviewer", "revision approved")
    assert runtime.repository.get_run(created.run_id).status == RunStatus.COMPLETED.value


def test_o8_l4_c3_source_state_and_lineage_errors_are_structured(tmp_path: Path) -> None:
    settings = _settings(tmp_path, "source-errors")
    source_runtime = WorkflowRuntime(
        database=Database(settings), settings=settings, model=FakeModel()
    )
    source = source_runtime.create_legacy_run(project_id="o8-l4-error-project", script=SCRIPT)
    runtime = _character_runtime(settings)
    with pytest.raises(WorkflowStepError) as not_ready:
        runtime.create_character_sheet_run(
            project_id="o8-l4-error-project", source_run_id=source.run_id
        )
    assert not_ready.value.code == ErrorCode.CHARACTER_SHEET_SOURCE_NOT_READY

    for review in source_runtime.repository.get_reviews(source.run_id):
        source_runtime.approve_review(review.id, "o8-l4-source-reviewer", "approved")
    with pytest.raises(WorkflowStepError) as cross_project:
        runtime.create_character_sheet_run(
            project_id="o8-l4-other-project", source_run_id=source.run_id
        )
    assert cross_project.value.code == ErrorCode.CHARACTER_SHEET_LINEAGE_INVALID

    source_run = runtime.repository.get_run(source.run_id)
    assert source_run is not None
    source_run.context_json["facts"][0]["evidence_ids"] = ["evidence-foreign"]
    runtime.repository.update_run(source.run_id, context_json=source_run.context_json)
    with pytest.raises(WorkflowStepError) as invalid_source:
        runtime.create_character_sheet_run(
            project_id="o8-l4-error-project", source_run_id=source.run_id
        )
    assert invalid_source.value.code == ErrorCode.EVIDENCE_MISSING
