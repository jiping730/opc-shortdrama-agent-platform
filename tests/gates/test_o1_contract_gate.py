from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import inspect

from agent_platform.db import Database
from agent_platform.domain import ArtifactConflict, ContractViolation, content_hash, stable_id
from agent_platform.providers import FakeModel
from agent_platform.repository import Repository
from agent_platform.schemas import Fact
from agent_platform.workflows.base import WorkflowRegistry
from agent_platform.workflows.script_to_storyboard import ScriptToStoryboardAdapter


def _repository(tmp_path: Path) -> Repository:
    database = Database(database_url=f"sqlite:///{tmp_path / 'o1.db'}")
    database.create_all()
    repository = Repository(database)
    repository.ensure_project("o1-project", "o1-workspace")
    return repository


def _script_version(repository: Repository, *, suffix: str = "") -> str:
    script_version_id = f"script-version-o1{suffix}"
    repository.create_script_version(
        script_version_id=script_version_id,
        project_id="o1-project",
        script_id="script-o1",
        title="O1 Contract",
        content="SCENE 1: Room\nA enters.",
        parser_version="inline.v1",
        version_no=1 if suffix.endswith("-a") or not suffix else 2,
    )
    return script_version_id


def test_o1_schema_has_versioned_script_scene_and_event_contract(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    inspector = inspect(repository.db.engine)
    assert {"script_versions", "scenes"} <= set(inspector.get_table_names())
    for table, columns in {
        "script_versions": {
            "id",
            "project_id",
            "script_id",
            "version_no",
            "content_hash",
            "schema_version",
        },
        "scenes": {
            "id",
            "scene_id",
            "script_version_id",
            "source_start",
            "source_end",
            "source_text",
            "schema_version",
        },
        "run_events": {"sequence", "schema_version", "correlation_id", "actor"},
    }.items():
        assert columns <= {item["name"] for item in inspector.get_columns(table)}

    unique_constraints = {
        constraint["name"] for constraint in inspector.get_unique_constraints("attempts")
    }
    unique_constraints |= {
        index["name"] for index in inspector.get_indexes("attempts") if index["unique"]
    }
    assert "uq_attempts_step_number" in unique_constraints
    assert "uq_attempts_idempotency_key" in unique_constraints
    external_constraints = {
        constraint["name"] for constraint in inspector.get_unique_constraints("external_calls")
    }
    external_constraints |= {
        index["name"] for index in inspector.get_indexes("external_calls") if index["unique"]
    }
    assert "uq_external_calls_idempotency_key" in external_constraints


def test_evidence_must_be_an_exact_slice_of_its_script_version(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    version_id = _script_version(repository)
    scene_id = "scene-o1"
    repository.create_scene(
        id=stable_id("scene-record", version_id, scene_id),
        scene_id=scene_id,
        script_version_id=version_id,
        scene_no=1,
        title="Room",
        source_start=0,
        source_end=23,
        source_text="SCENE 1: Room\nA enters.",
        content_hash=content_hash("SCENE 1: Room\nA enters."),
        schema_version="scene.v1",
    )

    with pytest.raises(ValueError, match="source_text"):
        repository.create_evidence(
            id="evidence-invalid",
            run_id="run-o1",
            script_id="script-o1",
            script_version_id=version_id,
            scene_id=scene_id,
            source_start=0,
            source_end=5,
            source_text="wrong",
            content_hash=content_hash("wrong"),
            schema_version="evidence.v1",
        )


def test_evidence_cannot_cross_script_versions(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    first = _script_version(repository, suffix="-a")
    second = _script_version(repository, suffix="-b")
    with pytest.raises(ContractViolation, match="unknown script version"):
        repository.create_evidence(
            id="evidence-unknown-version",
            run_id="run-o1",
            script_id="script-o1",
            script_version_id="missing-version",
            scene_id=None,
            source_start=0,
            source_end=5,
            source_text="SCENE",
            content_hash=content_hash("SCENE"),
            schema_version="evidence.v1",
        )
    assert first != second


def test_new_evidence_requires_a_script_version(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    with pytest.raises(ContractViolation, match="script_version_id is required"):
        repository.create_evidence(
            id="unversioned-evidence",
            run_id="run-o1",
            script_id="script-o1",
            script_version_id=None,
            scene_id=None,
            source_start=0,
            source_end=5,
            source_text="SCENE",
            content_hash=content_hash("SCENE"),
            schema_version="evidence.v1",
        )


def test_script_version_numbers_increment_for_changed_input(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    first = repository.create_script_version(
        script_version_id="script-version-first",
        project_id="o1-project",
        script_id="same-script",
        title="First",
        content="SCENE 1: First",
        parser_version="inline.v1",
    )
    second = repository.create_script_version(
        script_version_id="script-version-second",
        project_id="o1-project",
        script_id="same-script",
        title="Second",
        content="SCENE 1: Second",
        parser_version="inline.v1",
    )
    assert (first.version_no, second.version_no) == (1, 2)
    assert second.parent_version_id == first.id


def test_artifacts_are_immutable_and_events_have_monotonic_sequence(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    artifact_fields = {
        "id": "artifact-o1",
        "run_id": None,
        "artifact_type": "contract-test",
        "content_hash": content_hash({"value": 1}),
        "schema_version": "contract.v1",
        "content_uri": None,
        "content": '{"value": 1}',
        "parent_artifact_ids": [],
        "metadata_json": {},
    }
    first = repository.create_artifact(**artifact_fields)
    assert repository.create_artifact(**artifact_fields).id == first.id
    with pytest.raises(ArtifactConflict):
        repository.create_artifact(
            **{**artifact_fields, "content_hash": content_hash({"value": 2})}
        )

    version = repository.ensure_defaults(["step"], workflow_name="o1-events")
    repository.create_run(
        run_id="run-o1-events",
        project_id="o1-project",
        workflow_version_id=version.id,
        input_artifact_id=None,
        input_hash="input",
        correlation_id="correlation-o1",
        context={},
        step_names=["step"],
    )
    first_event = repository.create_event("run-o1-events", "run.created", {"value": 1})
    second_event = repository.create_event("run-o1-events", "step.started", {"value": 2})
    assert (first_event.sequence, second_event.sequence) == (1, 2)
    assert second_event.correlation_id == "correlation-o1"
    assert second_event.actor == "system"


def test_concurrent_event_writes_receive_distinct_sequences(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    version = repository.ensure_defaults(["step"], workflow_name="o1-concurrent-events")
    repository.create_run(
        run_id="run-o1-concurrent",
        project_id="o1-project",
        workflow_version_id=version.id,
        input_artifact_id=None,
        input_hash="input",
        correlation_id="correlation-o1-concurrent",
        context={},
        step_names=["step"],
    )

    def write_event(index: int) -> int:
        return repository.create_event(
            "run-o1-concurrent", "test.concurrent", {"index": index}
        ).sequence

    with ThreadPoolExecutor(max_workers=8) as executor:
        sequences = list(executor.map(write_event, range(16)))
    assert sorted(sequences) == list(range(1, 17))


def test_concurrent_attempt_and_external_call_writes_are_idempotent(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    version = repository.ensure_defaults(["step"], workflow_name="o1-concurrent-attempts")
    repository.create_run(
        run_id="run-o1-attempts",
        project_id="o1-project",
        workflow_version_id=version.id,
        input_artifact_id=None,
        input_hash="input",
        correlation_id="correlation-o1-attempts",
        context={},
        step_names=["step"],
    )
    fields = {
        "id": "attempt-o1-concurrent",
        "step_id": "step-o1-concurrent",
        "run_id": "run-o1-attempts",
        "workflow_version_id": version.id,
        "script_version_id": None,
        "attempt_no": 1,
        "input_snapshot": {"value": 1},
        "output_artifact_id": None,
        "model_version": "fake-v1",
        "prompt_version": "prompt.v1",
        "idempotency_key": "attempt-idem-o1-concurrent",
        "status": "running",
        "error_type": None,
        "schema_version": "attempt.v1",
    }
    with ThreadPoolExecutor(max_workers=4) as executor:
        attempts = list(executor.map(lambda _: repository.create_attempt(**fields), range(4)))
    assert {attempt.id for attempt in attempts} == {fields["id"]}

    external_fields = {
        "id": "external-o1-concurrent",
        "run_id": "run-o1-attempts",
        "provider": "fake",
        "operation": "step",
        "attempt_no": 1,
        "request_json": {"value": 1},
        "response_json": None,
        "status": "started",
        "error_code": None,
        "idempotency_key": "external-idem-o1-concurrent",
    }
    with ThreadPoolExecutor(max_workers=4) as executor:
        calls = list(
            executor.map(lambda _: repository.create_external_call(**external_fields), range(4))
        )
    assert {call.id for call in calls} == {external_fields["id"]}


def test_registry_resolves_multiple_versioned_adapters() -> None:
    registry = WorkflowRegistry()
    storyboard = ScriptToStoryboardAdapter(FakeModel())
    registry.register(storyboard)
    assert registry.resolve("script-to-storyboard", "1.0.0") is storyboard
    assert registry.definitions()[0].name == "script-to-storyboard"


def test_runtime_persists_script_scene_and_evidence_versions(runtime, script) -> None:
    result = runtime.create_legacy_run(project_id="o1-runtime", script=script)
    run = runtime.repository.get_run(result.run_id)
    assert run.script_version_id is not None
    version = runtime.repository.get_script_version(run.script_version_id)
    assert version is not None
    scenes = runtime.repository.get_scenes(version.id)
    evidence = runtime.repository.get_evidence(result.run_id)
    assert len(scenes) == len(run.context_json["scenes"]) == 2
    assert all(item.script_version_id == version.id for item in evidence)
    assert all(item.script_version_id == version.id for item in scenes)
    assert all(item["script_version_id"] == version.id for item in run.context_json["facts"])
    assert all(item["script_version_id"] == version.id for item in run.context_json["shots"])


def test_fact_cannot_reference_evidence_from_two_scenes() -> None:
    adapter = ScriptToStoryboardAdapter(FakeModel())
    with pytest.raises(Exception, match="one corresponding scene"):
        adapter.execute_step(
            "validate_facts",
            {
                "facts": [
                    Fact(
                        fact_id="fact-cross-scene",
                        kind="action",
                        value="crosses",
                        evidence_ids=["e1", "e2"],
                    ).model_dump(mode="json")
                ],
                "evidence": [
                    {"evidence_id": "e1", "scene_id": "scene-1"},
                    {"evidence_id": "e2", "scene_id": "scene-2"},
                ],
            },
        )
