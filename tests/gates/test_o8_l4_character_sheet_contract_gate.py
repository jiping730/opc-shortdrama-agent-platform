"""O8-L4 L4-0 pure Contract tests for character-sheet.v1."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field, ValidationError

SOURCE_TEXT = (
    "SCENE 1: Studio\n"
    "Lina holds a ticket and waits for the morning light.\n\n"
    "SCENE 2: Street\n"
    "Lina crosses the wet street under an umbrella."
)
SCRIPT_VERSION_ID = "script-version-o8-l4-fixture"
RUN_ID = "run-o8-l4-fixture"
CHARACTER_FACT_ID = "fact-o8-l4-lina"
EVIDENCE_ID = "evidence-o8-l4-lina"
FACT_ARTIFACT_ID = "artifact-o8-l4-facts"
SCENE_ARTIFACT_ID = "artifact-o8-l4-scenes"


class AttributeContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    value: str = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)


class ContinuityNoteContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)


class CharacterRecordContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_id: str = Field(pattern=r"^character_[a-f0-9]{16}$")
    name: str = Field(min_length=1)
    normalized_name: str = Field(min_length=1)
    scene_ids: list[str] = Field(min_length=1)
    fact_ids: list[str] = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)
    source_artifact_ids: list[str] = Field(min_length=1)
    known_attributes: list[AttributeContract]
    continuity_notes: list[ContinuityNoteContract]
    schema_version: str = "character-sheet.character.v1"


class CharacterSheetContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "character-sheet.v1"
    source: dict[str, Any]
    characters: list[CharacterRecordContract] = Field(min_length=1)


def _stable_character_id(script_version_id: str, normalized_name: str) -> str:
    value = f"character-sheet.v1|{script_version_id}|{normalized_name}"
    return f"character_{hashlib.sha256(value.encode()).hexdigest()[:16]}"


def _fixture() -> dict[str, Any]:
    source_start = SOURCE_TEXT.index("Lina holds")
    source_end = SOURCE_TEXT.index("\n\nSCENE 2")
    return {
        "script_version_id": SCRIPT_VERSION_ID,
        "run_id": RUN_ID,
        "status": "completed",
        "source_text": SOURCE_TEXT,
        "source_hash": hashlib.sha256(SOURCE_TEXT.encode()).hexdigest(),
        "artifact_ids": [SCENE_ARTIFACT_ID, FACT_ARTIFACT_ID],
        "scenes": [
            {"scene_id": "scene-o8-l4-1", "scene_no": 1},
            {"scene_id": "scene-o8-l4-2", "scene_no": 2},
        ],
        "evidence": [
            {
                "evidence_id": EVIDENCE_ID,
                "scene_id": "scene-o8-l4-1",
                "source_start": source_start,
                "source_end": source_end,
                "source_text": SOURCE_TEXT[source_start:source_end],
                "script_version_id": SCRIPT_VERSION_ID,
            }
        ],
        "facts": [
            {
                "fact_id": CHARACTER_FACT_ID,
                "kind": "character",
                "value": "Lina",
                "scene_id": "scene-o8-l4-1",
                "evidence_ids": [EVIDENCE_ID],
                "script_version_id": SCRIPT_VERSION_ID,
                "source_artifact_ids": [FACT_ARTIFACT_ID],
            }
        ],
        "characters": [
            {
                "character_id": _stable_character_id(SCRIPT_VERSION_ID, "Lina"),
                "name": "Lina",
                "normalized_name": "Lina",
                "scene_ids": ["scene-o8-l4-1"],
                "fact_ids": [CHARACTER_FACT_ID],
                "evidence_ids": [EVIDENCE_ID],
                "source_artifact_ids": [FACT_ARTIFACT_ID],
                "known_attributes": [],
                "continuity_notes": [],
                "schema_version": "character-sheet.character.v1",
            }
        ],
    }


def _validate_lineage(source: dict[str, Any], payload: CharacterSheetContract) -> None:
    evidence_by_id = {item["evidence_id"]: item for item in source["evidence"]}
    facts_by_id = {item["fact_id"]: item for item in source["facts"]}
    scenes_by_id = {item["scene_id"]: item for item in source["scenes"]}
    allowed_artifacts = set(source["artifact_ids"])

    assert source["status"] == "completed"
    assert payload.source["run_id"] == source["run_id"]
    assert payload.source["script_version_id"] == source["script_version_id"]
    for character in payload.characters:
        assert character.source_artifact_ids
        assert set(character.source_artifact_ids) <= allowed_artifacts
        assert character.character_id == _stable_character_id(
            source["script_version_id"], character.normalized_name
        )
        assert set(character.scene_ids) <= scenes_by_id.keys()
        assert set(character.fact_ids) <= facts_by_id.keys()
        for fact_id in character.fact_ids:
            fact = facts_by_id[fact_id]
            assert fact["kind"] == "character"
            assert fact["script_version_id"] == source["script_version_id"]
            assert set(fact["evidence_ids"]) <= set(character.evidence_ids)
        for evidence_id in character.evidence_ids:
            evidence = evidence_by_id[evidence_id]
            assert evidence["script_version_id"] == source["script_version_id"]
            assert (
                source["source_text"][evidence["source_start"] : evidence["source_end"]]
                == (evidence["source_text"])
            )


def test_o8_l4_c0_scope_allows_only_a_pure_character_sheet_projector() -> None:
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    projector = root / "agent_platform" / "character_sheet.py"
    tree = ast.parse(projector.read_text(encoding="utf-8"))
    imported_modules = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    }
    imported_modules.update(
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    )
    assert (
        not {"agent_platform.runtime", "agent_platform.db", "fastapi", "sqlalchemy"}
        & imported_modules
    )
    for name in ("api.py", "db.py", "runtime.py", "providers.py", "queue.py"):
        assert "character_sheet" not in (root / "agent_platform" / name).read_text(encoding="utf-8")


def test_o8_l4_c1_schema_and_stable_ids_are_deterministic() -> None:
    source = _fixture()
    payload = {
        "schema_version": "character-sheet.v1",
        "source": {
            "run_id": RUN_ID,
            "project_id": "project-o8-l4-fixture",
            "script_version_id": SCRIPT_VERSION_ID,
            "workflow_version": "workflow_script_to_character_sheet_v1",
            "source_hash": source["source_hash"],
            "source_artifact_ids": [FACT_ARTIFACT_ID, SCENE_ARTIFACT_ID],
            "status": "candidate",
        },
        "characters": source["characters"],
    }
    first = CharacterSheetContract.model_validate(json.loads(json.dumps(payload)))
    second = CharacterSheetContract.model_validate(json.loads(json.dumps(payload)))
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.characters[0].character_id == _stable_character_id(SCRIPT_VERSION_ID, "Lina")
    with pytest.raises(ValidationError):
        CharacterSheetContract.model_validate({**payload, "unexpected": True})


def test_o8_l4_c2_evidence_and_artifact_lineage_reject_invalid_payloads() -> None:
    source = _fixture()
    payload = CharacterSheetContract(
        schema_version="character-sheet.v1",
        source={
            "run_id": RUN_ID,
            "project_id": "project-o8-l4-fixture",
            "script_version_id": SCRIPT_VERSION_ID,
            "workflow_version": "workflow_script_to_character_sheet_v1",
            "source_hash": source["source_hash"],
            "source_artifact_ids": [FACT_ARTIFACT_ID, SCENE_ARTIFACT_ID],
            "status": "candidate",
        },
        characters=source["characters"],
    )
    _validate_lineage(source, payload)

    invalid = payload.model_dump(mode="json")
    invalid["characters"][0]["evidence_ids"] = []
    with pytest.raises(ValidationError):
        CharacterSheetContract.model_validate(invalid)

    invalid = payload.model_dump(mode="json")
    invalid["characters"][0]["source_artifact_ids"] = ["artifact-foreign-run"]
    invalid_payload = CharacterSheetContract.model_validate(invalid)
    with pytest.raises(AssertionError):
        _validate_lineage(source, invalid_payload)
