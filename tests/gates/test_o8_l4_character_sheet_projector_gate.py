"""O8-L4 L4-1 tests for the pure character-sheet projector."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest
from pydantic import ValidationError

from agent_platform.character_sheet import (
    CharacterSheetProjection,
    CharacterSheetProjectionError,
    project_character_sheet,
    validate_character_sheet,
)
from agent_platform.domain import content_hash

SCRIPT_VERSION_ID = "script-version-o8-l4-projector"
RUN_ID = "run-o8-l4-projector"
PROJECT_ID = "project-o8-l4-projector"
WORKFLOW_VERSION = "workflow_script_to_character_sheet_v1"
SCENE_ARTIFACT = "artifact-o8-l4-scenes"
FACT_ARTIFACT = "artifact-o8-l4-facts"
STORYBOARD_ARTIFACT = "artifact-o8-l4-storyboard"


def _source_fixture() -> dict[str, Any]:
    source_text = (
        "SCENE 1: Studio\n"
        "Lina holds a ticket and waits for the morning light.\n\n"
        "SCENE 2: Street\n"
        "Ｌｉｎａ crosses the wet street under an umbrella.\n"
        "Mira watches from the doorway."
    )
    scene_two_start = source_text.index("SCENE 2")
    scene_one_end = scene_two_start - 2
    lina_one_start = source_text.index("Lina holds")
    lina_one_end = source_text.index("\n\nSCENE 2")
    lina_two_start = source_text.index("Ｌｉｎａ crosses")
    lina_two_end = source_text.index("\nMira watches")
    mira_start = source_text.index("Mira watches")
    artifacts = [SCENE_ARTIFACT, FACT_ARTIFACT, STORYBOARD_ARTIFACT]
    return {
        "run_id": RUN_ID,
        "project_id": PROJECT_ID,
        "script_version_id": SCRIPT_VERSION_ID,
        "workflow_version": WORKFLOW_VERSION,
        "status": "completed",
        "source_text": source_text,
        "source_hash": content_hash(source_text),
        "artifact_ids": artifacts,
        "artifact_run_ids": {artifact_id: RUN_ID for artifact_id in artifacts},
        "scenes": [
            {
                "scene_id": "scene-o8-l4-1",
                "scene_no": 1,
                "script_version_id": SCRIPT_VERSION_ID,
                "source_start": 0,
                "source_end": scene_one_end,
                "source_text": source_text[:scene_one_end],
            },
            {
                "scene_id": "scene-o8-l4-2",
                "scene_no": 2,
                "script_version_id": SCRIPT_VERSION_ID,
                "source_start": scene_two_start,
                "source_end": len(source_text),
                "source_text": source_text[scene_two_start:],
            },
        ],
        "evidence": [
            {
                "evidence_id": "evidence-o8-l4-lina-1",
                "script_version_id": SCRIPT_VERSION_ID,
                "scene_id": "scene-o8-l4-1",
                "source_start": lina_one_start,
                "source_end": lina_one_end,
                "source_text": source_text[lina_one_start:lina_one_end],
            },
            {
                "evidence_id": "evidence-o8-l4-lina-2",
                "script_version_id": SCRIPT_VERSION_ID,
                "scene_id": "scene-o8-l4-2",
                "source_start": lina_two_start,
                "source_end": lina_two_end,
                "source_text": source_text[lina_two_start:lina_two_end],
            },
            {
                "evidence_id": "evidence-o8-l4-mira",
                "script_version_id": SCRIPT_VERSION_ID,
                "scene_id": "scene-o8-l4-2",
                "source_start": mira_start,
                "source_end": len(source_text),
                "source_text": source_text[mira_start:],
            },
        ],
        "facts": [
            {
                "fact_id": "fact-o8-l4-lina-1",
                "kind": "character",
                "value": "Lina",
                "scene_id": "scene-o8-l4-1",
                "evidence_ids": ["evidence-o8-l4-lina-1"],
                "source_artifact_ids": [FACT_ARTIFACT],
                "script_version_id": SCRIPT_VERSION_ID,
            },
            {
                "fact_id": "fact-o8-l4-lina-2",
                "kind": "character",
                "value": "Ｌｉｎａ",
                "scene_id": "scene-o8-l4-2",
                "evidence_ids": ["evidence-o8-l4-lina-2"],
                "source_artifact_ids": [FACT_ARTIFACT],
                "script_version_id": SCRIPT_VERSION_ID,
            },
            {
                "fact_id": "fact-o8-l4-mira",
                "kind": "character",
                "value": "Mira",
                "scene_id": "scene-o8-l4-2",
                "evidence_ids": ["evidence-o8-l4-mira"],
                "source_artifact_ids": [FACT_ARTIFACT],
                "script_version_id": SCRIPT_VERSION_ID,
            },
        ],
    }


def test_o8_l4_l1_projector_is_pure_and_deterministic() -> None:
    source = _source_fixture()
    original = deepcopy(source)

    first = project_character_sheet(source)
    second = project_character_sheet(source)

    assert source == original
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.schema_version == "character-sheet.v1"
    assert first.source.status == "candidate"
    assert first.source.source_artifact_ids == [
        SCENE_ARTIFACT,
        FACT_ARTIFACT,
        STORYBOARD_ARTIFACT,
    ]
    assert [character.normalized_name for character in first.characters] == ["Lina", "Mira"]
    lina = first.characters[0]
    assert lina.name == "Lina"
    assert lina.scene_ids == ["scene-o8-l4-1", "scene-o8-l4-2"]
    assert lina.fact_ids == ["fact-o8-l4-lina-1", "fact-o8-l4-lina-2"]
    assert lina.evidence_ids == ["evidence-o8-l4-lina-1", "evidence-o8-l4-lina-2"]
    assert lina.known_attributes == []
    assert lina.continuity_notes == []
    assert first.characters[0].character_id != first.characters[1].character_id


def test_o8_l4_l1_projector_validates_lineage_and_rejects_invention() -> None:
    source = _source_fixture()
    projection = project_character_sheet(source)

    validate_character_sheet(source, projection.model_dump(mode="json"))

    bad_evidence = _source_fixture()
    bad_evidence["evidence"][0]["source_text"] = "invented evidence"
    with pytest.raises(CharacterSheetProjectionError) as evidence_error:
        project_character_sheet(bad_evidence)
    assert evidence_error.value.code == "evidence_missing"

    bad_artifact = _source_fixture()
    bad_artifact["facts"][0]["source_artifact_ids"] = ["artifact-foreign-run"]
    with pytest.raises(CharacterSheetProjectionError) as artifact_error:
        project_character_sheet(bad_artifact)
    assert artifact_error.value.code == "artifact_lineage_invalid"

    invented_character = _source_fixture()
    invented_character["facts"][0]["value"] = "Invented Character"
    with pytest.raises(CharacterSheetProjectionError) as value_error:
        project_character_sheet(invented_character)
    assert value_error.value.code == "evidence_missing"


def test_o8_l4_l1_schema_is_closed_and_cross_version_payload_is_rejected() -> None:
    source = _source_fixture()
    projection = project_character_sheet(source)
    with pytest.raises(ValidationError):
        CharacterSheetProjection.model_validate(
            {**projection.model_dump(mode="json"), "unexpected": True}
        )

    foreign = _source_fixture()
    foreign["facts"][0]["script_version_id"] = "script-version-foreign"
    with pytest.raises(CharacterSheetProjectionError) as version_error:
        project_character_sheet(foreign)
    assert version_error.value.code == "character_sheet_lineage_invalid"
