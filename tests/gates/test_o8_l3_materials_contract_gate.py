"""O8-L3 C0-C2 Contract tests for the pure materials projector."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict

import pytest
from pydantic import ValidationError

from agent_platform.domain import content_hash
from agent_platform.materials import (
    MaterialsProjection,
    MaterialsProjectionError,
    project_materials,
    validate_materials_projection,
)

SCRIPT_VERSION_ID = "script-version-o8-l3-fixture"
RUN_ID = "run-o8-l3-fixture"
PROJECT_ID = "project-o8-l3-fixture"
WORKFLOW_VERSION = "workflow_script_to_storyboard_v1"
SCENE_INDEX_ARTIFACT = "artifact-o8-l3-scene-index"
FACTS_ARTIFACT = "artifact-o8-l3-facts"
STORYBOARD_ARTIFACT = "artifact-o8-l3-storyboard"


def _source_fixture() -> Dict[str, Any]:
    script = (
        "SCENE 1: Studio\n"
        "角色：Lina；场景：Studio；道具：Ticket。\n"
        "Lina holds the ticket and whispers: I will try again.\n"
        "\n"
        "SCENE 2: Street\n"
        "角色：Ｌｉｎａ；场景：Street；道具：Umbrella。\n"
        "Ｌｉｎａ walks into the rain."
    )
    second_start = script.index("SCENE 2")
    first_end = second_start - 2
    second_end = len(script)
    scenes = [
        {
            "scene_id": "scene-o8-l3-1",
            "scene_no": 1,
            "title": "SCENE 1: Studio",
            "source_start": 0,
            "source_end": first_end,
            "source_text": script[:first_end],
            "evidence_ids": ["evidence-o8-l3-1"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "scene_id": "scene-o8-l3-2",
            "scene_no": 2,
            "title": "SCENE 2: Street",
            "source_start": second_start,
            "source_end": second_end,
            "source_text": script[second_start:second_end],
            "evidence_ids": ["evidence-o8-l3-2"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
    ]
    evidence = [
        {
            "evidence_id": "evidence-o8-l3-1",
            "script_version_id": SCRIPT_VERSION_ID,
            "scene_id": scenes[0]["scene_id"],
            "source_start": 0,
            "source_end": first_end,
            "source_text": scenes[0]["source_text"],
        },
        {
            "evidence_id": "evidence-o8-l3-2",
            "script_version_id": SCRIPT_VERSION_ID,
            "scene_id": scenes[1]["scene_id"],
            "source_start": second_start,
            "source_end": second_end,
            "source_text": scenes[1]["source_text"],
        },
    ]
    facts = [
        {
            "fact_id": "fact-o8-l3-character-1",
            "scene_id": scenes[0]["scene_id"],
            "kind": "character",
            "value": "Lina",
            "evidence_ids": ["evidence-o8-l3-1"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-location-1",
            "scene_id": scenes[0]["scene_id"],
            "kind": "location",
            "value": "Studio",
            "evidence_ids": ["evidence-o8-l3-1"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-prop-1",
            "scene_id": scenes[0]["scene_id"],
            "kind": "prop",
            "value": "Ticket",
            "evidence_ids": ["evidence-o8-l3-1"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-character-2",
            "scene_id": scenes[1]["scene_id"],
            "kind": "character",
            "value": "Ｌｉｎａ",
            "evidence_ids": ["evidence-o8-l3-2"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-location-2",
            "scene_id": scenes[1]["scene_id"],
            "kind": "location",
            "value": "Street",
            "evidence_ids": ["evidence-o8-l3-2"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-prop-2",
            "scene_id": scenes[1]["scene_id"],
            "kind": "prop",
            "value": "Umbrella",
            "evidence_ids": ["evidence-o8-l3-2"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
    ]
    shots = [
        {
            "scene_id": scenes[0]["scene_id"],
            "shot_id": "shot-o8-l3-1",
            "shot_type": "medium",
            "duration_hint": "3-5s",
            "location": "Studio",
            "characters": ["Lina"],
            "action": "Lina holds the ticket",
            "camera": "locked medium shot",
            "dialogue_or_voiceover": "I will try again.",
            "visual_intent": "show the decision to continue",
            "evidence_ids": ["evidence-o8-l3-1"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "scene_id": scenes[1]["scene_id"],
            "shot_id": "shot-o8-l3-2",
            "shot_type": "wide",
            "duration_hint": "4-6s",
            "location": "Street",
            "characters": ["Ｌｉｎａ"],
            "action": "Ｌｉｎａ walks into the rain",
            "camera": "slow follow",
            "dialogue_or_voiceover": "",
            "visual_intent": "establish the rainy street",
            "evidence_ids": ["evidence-o8-l3-2"],
            "script_version_id": SCRIPT_VERSION_ID,
        },
    ]
    artifact_ids = {
        "scene_index": SCENE_INDEX_ARTIFACT,
        "facts": FACTS_ARTIFACT,
        "storyboard": STORYBOARD_ARTIFACT,
    }
    return {
        "run_id": RUN_ID,
        "project_id": PROJECT_ID,
        "script_version_id": SCRIPT_VERSION_ID,
        "workflow_version": WORKFLOW_VERSION,
        "status": "completed",
        "source_text": script,
        "source_hash": content_hash(script),
        "artifact_ids": artifact_ids,
        "artifact_run_ids": {artifact_id: RUN_ID for artifact_id in artifact_ids.values()},
        "evidence": evidence,
        "scenes": scenes,
        "facts": facts,
        "shots": shots,
    }


def _rebind_script_version(source: Dict[str, Any], script_version_id: str) -> None:
    source["script_version_id"] = script_version_id
    for collection in (source["evidence"], source["scenes"], source["facts"], source["shots"]):
        for item in collection:
            item["script_version_id"] = script_version_id


def test_o8_l3_c0_is_read_only_and_has_no_runtime_side_effects() -> None:
    source = _source_fixture()
    original = deepcopy(source)

    projection = project_materials(source)

    assert source == original
    assert projection.source.status == "ready"
    assert "model_calls" not in source
    assert "external_calls" not in source


def test_o8_l3_c1_schema_ids_and_projection_hash_are_deterministic() -> None:
    source = _source_fixture()
    first = project_materials(source)
    second = project_materials(source)

    assert first == second
    assert first.source.projection_hash == second.source.projection_hash
    assert len(first.characters) == 1
    assert first.characters[0].name == "Lina"
    assert first.characters[0].scene_ids == ["scene-o8-l3-1", "scene-o8-l3-2"]
    assert len(first.locations) == 2
    assert len(first.props) == 2

    with pytest.raises(ValidationError):
        MaterialsProjection.model_validate({**first.model_dump(mode="json"), "unexpected": True})

    rebound = _source_fixture()
    _rebind_script_version(rebound, "script-version-o8-l3-other")
    rebound_projection = project_materials(rebound)
    assert rebound_projection.characters[0].material_id != first.characters[0].material_id


def test_o8_l3_c2_validates_evidence_ranges_and_artifact_lineage() -> None:
    source = _source_fixture()
    projection = project_materials(source)

    validate_materials_projection(source, projection.model_dump(mode="json"))
    for collection in (
        projection.scenes,
        projection.characters,
        projection.locations,
        projection.props,
        projection.shots,
    ):
        for record in collection:
            assert record.evidence_ids
            assert record.source_artifact_ids

    bad_range = _source_fixture()
    bad_range["evidence"][0]["source_text"] = "invented source"
    with pytest.raises(MaterialsProjectionError, match="Evidence range") as range_error:
        project_materials(bad_range)
    assert range_error.value.code == "evidence_missing"

    bad_version = _source_fixture()
    bad_version["evidence"][0]["script_version_id"] = "script-version-foreign"
    with pytest.raises(MaterialsProjectionError, match="another ScriptVersion") as version_error:
        project_materials(bad_version)
    assert version_error.value.code == "evidence_missing"

    bad_artifact = _source_fixture()
    bad_artifact["artifact_run_ids"][FACTS_ARTIFACT] = "run-foreign"
    with pytest.raises(MaterialsProjectionError, match="another Run") as artifact_error:
        project_materials(bad_artifact)
    assert artifact_error.value.code == "artifact_lineage_invalid"

    invented_fact = _source_fixture()
    invented_fact["facts"][0]["value"] = "Invented Character"
    with pytest.raises(MaterialsProjectionError, match="not supported") as value_error:
        project_materials(invented_fact)
    assert value_error.value.code == "evidence_missing"
