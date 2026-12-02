"""Pure, evidence-first projections for the O8-L4 character-sheet Contract.

The projector accepts a completed storyboard Run source mapping and returns a
deterministic ``character-sheet.v1`` candidate. It intentionally has no
Runtime, database, API, Provider, queue, or external-service dependency.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Literal, Mapping, Tuple, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .domain import content_hash

__all__ = [
    "CharacterAttribute",
    "CharacterContinuityNote",
    "CharacterRecord",
    "CharacterSheetProjection",
    "CharacterSheetProjectionError",
    "CharacterSheetSource",
    "project_character_sheet",
    "validate_character_sheet",
]


class CharacterSheetProjectionError(ValueError):
    """A structured failure while validating or building a character sheet."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class CharacterSheetSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    project_id: str
    script_version_id: str
    workflow_version: str
    source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_artifact_ids: List[str] = Field(min_length=1)
    status: Literal["candidate"]


class CharacterAttribute(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    value: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)


class CharacterContinuityNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)


class CharacterRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_id: str = Field(pattern=r"^character_[a-f0-9]{16}$")
    name: str = Field(min_length=1)
    normalized_name: str = Field(min_length=1)
    scene_ids: List[str] = Field(min_length=1)
    fact_ids: List[str] = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)
    source_artifact_ids: List[str] = Field(min_length=1)
    known_attributes: List[CharacterAttribute]
    continuity_notes: List[CharacterContinuityNote]
    schema_version: Literal["character-sheet.character.v1"]


class CharacterSheetProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["character-sheet.v1"]
    source: CharacterSheetSource
    characters: List[CharacterRecord] = Field(min_length=1)


def _fail(code: str, message: str) -> CharacterSheetProjectionError:
    return CharacterSheetProjectionError(code, message)


def _mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _fail("schema_validation_failed", f"{label} must be an object")
    return value


def _items(value: Any, label: str) -> List[Mapping[str, Any]]:
    if not isinstance(value, list):
        raise _fail("schema_validation_failed", f"{label} must be an array")
    result: List[Mapping[str, Any]] = []
    for item in value:
        result.append(_mapping(item, label))
    return result


def _text(item: Mapping[str, Any], key: str, label: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _fail("schema_validation_failed", f"{label}.{key} must be a non-empty string")
    return value


def _string_list(item: Mapping[str, Any], key: str, label: str) -> List[str]:
    value = item.get(key)
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(entry, str) and entry for entry in value)
    ):
        raise _fail("schema_validation_failed", f"{label}.{key} must be a non-empty string array")
    return list(value)


def _normalize(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()
    return re.sub(r"\s+", " ", normalized)


def _character_id(script_version_id: str, normalized_name: str) -> str:
    value = f"character-sheet.v1|{script_version_id}|{normalized_name}"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
    return f"character_{digest}"


def _artifact_ids(source: Mapping[str, Any], run_id: str) -> List[str]:
    raw_artifacts = source.get("artifact_ids")
    if (
        not isinstance(raw_artifacts, list)
        or not raw_artifacts
        or not all(isinstance(item, str) and item for item in raw_artifacts)
        or len(set(raw_artifacts)) != len(raw_artifacts)
    ):
        raise _fail("artifact_lineage_invalid", "source Artifact IDs are invalid")
    artifact_run_ids = _mapping(source.get("artifact_run_ids"), "artifact_run_ids")
    for artifact_id in raw_artifacts:
        if artifact_run_ids.get(artifact_id) != run_id:
            raise _fail("artifact_lineage_invalid", "Artifact belongs to another Run")
    return list(raw_artifacts)


def _validate_source(
    source: Mapping[str, Any],
) -> Tuple[
    str,
    str,
    str,
    str,
    List[str],
    Dict[str, Mapping[str, Any]],
    Dict[str, Mapping[str, Any]],
    List[Mapping[str, Any]],
]:
    status = source.get("status")
    if status != "completed":
        raise _fail("character_sheet_source_not_ready", "source Run is not completed")

    source_text = _text(source, "source_text", "source")
    run_id = _text(source, "run_id", "source")
    project_id = _text(source, "project_id", "source")
    script_version_id = _text(source, "script_version_id", "source")
    workflow_version = _text(source, "workflow_version", "source")
    if source.get("source_hash") != content_hash(source_text):
        raise _fail("character_sheet_lineage_invalid", "source hash does not match text")
    artifact_ids = _artifact_ids(source, run_id)

    scenes_by_id: Dict[str, Mapping[str, Any]] = {}
    for scene in _items(source.get("scenes"), "scenes"):
        scene_id = _text(scene, "scene_id", "scene")
        if scene_id in scenes_by_id:
            raise _fail("schema_validation_failed", "Scene IDs must be unique")
        if scene.get("script_version_id") != script_version_id:
            raise _fail("character_sheet_lineage_invalid", "Scene belongs to another ScriptVersion")
        scene_no = scene.get("scene_no")
        if not isinstance(scene_no, int) or scene_no < 1:
            raise _fail("schema_validation_failed", "Scene number is invalid")
        scenes_by_id[scene_id] = scene

    evidence_by_id: Dict[str, Mapping[str, Any]] = {}
    for evidence in _items(source.get("evidence"), "evidence"):
        evidence_id = _text(evidence, "evidence_id", "evidence")
        if evidence_id in evidence_by_id:
            raise _fail("schema_validation_failed", "Evidence IDs must be unique")
        if evidence.get("script_version_id") != script_version_id:
            raise _fail(
                "character_sheet_lineage_invalid", "Evidence belongs to another ScriptVersion"
            )
        scene_id = _text(evidence, "scene_id", "evidence")
        if scene_id not in scenes_by_id:
            raise _fail("evidence_missing", "Evidence belongs to an unknown Scene")
        start = evidence.get("source_start")
        end = evidence.get("source_end")
        if (
            not isinstance(start, int)
            or not isinstance(end, int)
            or start < 0
            or end < start
            or end > len(source_text)
        ):
            raise _fail("schema_validation_failed", "Evidence range is invalid")
        if source_text[start:end] != _text(evidence, "source_text", "evidence"):
            raise _fail("evidence_missing", "Evidence range does not match source text")
        evidence_by_id[evidence_id] = evidence

    facts = _items(source.get("facts"), "facts")
    fact_ids: set[str] = set()
    for fact in facts:
        fact_id = _text(fact, "fact_id", "fact")
        if fact_id in fact_ids:
            raise _fail("schema_validation_failed", "Fact IDs must be unique")
        fact_ids.add(fact_id)

    return (
        run_id,
        project_id,
        script_version_id,
        workflow_version,
        artifact_ids,
        scenes_by_id,
        evidence_by_id,
        facts,
    )


def _validated_character_facts(
    *,
    facts: Iterable[Mapping[str, Any]],
    script_version_id: str,
    artifact_ids: List[str],
    scenes_by_id: Mapping[str, Mapping[str, Any]],
    evidence_by_id: Mapping[str, Mapping[str, Any]],
) -> List[Mapping[str, Any]]:
    validated: List[Mapping[str, Any]] = []
    allowed_artifacts = set(artifact_ids)
    for fact in facts:
        if fact.get("kind") != "character":
            continue
        fact_id = _text(fact, "fact_id", "fact")
        if fact.get("script_version_id") != script_version_id:
            raise _fail(
                "character_sheet_lineage_invalid", f"Fact {fact_id} belongs to another version"
            )
        value = _text(fact, "value", "fact")
        scene_id = fact.get("scene_id")
        if scene_id is not None and (
            not isinstance(scene_id, str) or not scene_id or scene_id not in scenes_by_id
        ):
            raise _fail(
                "character_sheet_lineage_invalid", f"Fact {fact_id} belongs to an unknown Scene"
            )
        fact_evidence_ids = _string_list(fact, "evidence_ids", "fact")
        source_artifact_ids = _string_list(fact, "source_artifact_ids", "fact")
        if not set(source_artifact_ids) <= allowed_artifacts:
            raise _fail(
                "artifact_lineage_invalid", f"Fact {fact_id} references an unknown Artifact"
            )
        fact_evidence: List[Mapping[str, Any]] = []
        for evidence_id in fact_evidence_ids:
            evidence = evidence_by_id.get(evidence_id)
            if evidence is None:
                raise _fail("evidence_missing", f"Fact {fact_id} references unknown Evidence")
            if scene_id is None:
                scene_id = evidence["scene_id"]
            if evidence["scene_id"] != scene_id:
                raise _fail("evidence_missing", f"Fact {fact_id} Evidence crosses Scene boundary")
            fact_evidence.append(evidence)
        if scene_id is None:
            raise _fail("evidence_missing", f"Fact {fact_id} cannot resolve one Scene")
        normalized_value = _normalize(value)
        if not any(normalized_value in _normalize(item["source_text"]) for item in fact_evidence):
            raise _fail("evidence_missing", f"Fact {fact_id} is not supported by its Evidence")
        normalized_fact = dict(fact)
        normalized_fact["scene_id"] = scene_id
        validated.append(normalized_fact)
    if not validated:
        raise _fail("schema_validation_failed", "source contains no character facts")
    return validated


def _build_payload(source: Mapping[str, Any]) -> Dict[str, Any]:
    (
        run_id,
        project_id,
        script_version_id,
        workflow_version,
        artifact_ids,
        scenes_by_id,
        evidence_by_id,
        facts,
    ) = _validate_source(source)
    character_facts = _validated_character_facts(
        facts=facts,
        script_version_id=script_version_id,
        artifact_ids=artifact_ids,
        scenes_by_id=scenes_by_id,
        evidence_by_id=evidence_by_id,
    )
    scene_order = {scene_id: scene["scene_no"] for scene_id, scene in scenes_by_id.items()}
    grouped: Dict[str, Dict[str, Any]] = {}
    artifact_order = {artifact_id: index for index, artifact_id in enumerate(artifact_ids)}

    for fact in character_facts:
        normalized_name = _normalize(fact["value"])
        entry = grouped.setdefault(
            normalized_name,
            {
                "character_id": _character_id(script_version_id, normalized_name),
                "name": fact["value"],
                "normalized_name": normalized_name,
                "scene_ids": [],
                "fact_ids": [],
                "evidence_ids": [],
                "source_artifact_ids": [],
                "known_attributes": [],
                "continuity_notes": [],
                "schema_version": "character-sheet.character.v1",
            },
        )
        scene_id = fact["scene_id"]
        if scene_id not in entry["scene_ids"]:
            entry["scene_ids"].append(scene_id)
        fact_id = fact["fact_id"]
        if fact_id not in entry["fact_ids"]:
            entry["fact_ids"].append(fact_id)
        for evidence_id in fact["evidence_ids"]:
            if evidence_id not in entry["evidence_ids"]:
                entry["evidence_ids"].append(evidence_id)
        for artifact_id in fact["source_artifact_ids"]:
            if artifact_id not in entry["source_artifact_ids"]:
                entry["source_artifact_ids"].append(artifact_id)

    for entry in grouped.values():
        entry["scene_ids"].sort(key=lambda scene_id: (scene_order[scene_id], scene_id))
        entry["evidence_ids"].sort(
            key=lambda evidence_id: (
                scene_order[evidence_by_id[evidence_id]["scene_id"]],
                evidence_by_id[evidence_id]["source_start"],
                evidence_id,
            )
        )
        entry["source_artifact_ids"].sort(key=lambda artifact_id: artifact_order[artifact_id])

    payload: Dict[str, Any] = {
        "schema_version": "character-sheet.v1",
        "source": {
            "run_id": run_id,
            "project_id": project_id,
            "script_version_id": script_version_id,
            "workflow_version": workflow_version,
            "source_hash": source["source_hash"],
            "source_artifact_ids": list(artifact_ids),
            "status": "candidate",
        },
        "characters": sorted(
            grouped.values(),
            key=lambda item: (
                scene_order[item["scene_ids"][0]],
                item["normalized_name"],
                item["character_id"],
            ),
        ),
    }
    return payload


def project_character_sheet(source: Mapping[str, Any]) -> CharacterSheetProjection:
    """Build a deterministic, evidence-backed character-sheet candidate."""

    if not isinstance(source, Mapping):
        raise _fail("schema_validation_failed", "source must be an object")
    try:
        projection = CharacterSheetProjection.model_validate(_build_payload(source))
    except CharacterSheetProjectionError:
        raise
    except ValidationError as exc:
        raise _fail("schema_validation_failed", "character-sheet.v1 validation failed") from exc
    return projection


def validate_character_sheet(
    source: Mapping[str, Any],
    projection: Union[Mapping[str, Any], CharacterSheetProjection],
) -> CharacterSheetProjection:
    """Validate an existing candidate against its source and deterministic rules."""

    try:
        parsed = (
            projection
            if isinstance(projection, CharacterSheetProjection)
            else CharacterSheetProjection.model_validate(projection)
        )
    except ValidationError as exc:
        raise _fail("schema_validation_failed", "character-sheet.v1 validation failed") from exc
    expected = project_character_sheet(source)
    if parsed.model_dump(mode="json") != expected.model_dump(mode="json"):
        raise _fail(
            "character_sheet_lineage_invalid", "character-sheet projection is not deterministic"
        )
    return parsed
