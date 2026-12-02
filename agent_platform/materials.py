"""Pure, read-only projections for the O8-L3 materials Contract.

This module deliberately has no database, Runtime, Provider, ToolRegistry, or
FastAPI dependency. The API layer can adapt a completed Run into the source
mapping accepted by :func:`project_materials` and serialize the returned
Pydantic model without giving the projection any write capability.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List, Literal, Mapping, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .domain import content_hash, stable_id

__all__ = [
    "MaterialsProjection",
    "MaterialsProjectionError",
    "NamedMaterial",
    "SceneMaterial",
    "ShotMaterial",
    "project_materials",
    "validate_materials_projection",
]


class MaterialsProjectionError(ValueError):
    """A structured failure while validating or building a materials view."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class MaterialsSourceInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    project_id: str
    script_version_id: str
    workflow_version: str
    source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    artifact_ids: Dict[str, str]
    projection_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    status: Literal["ready"]


class SceneMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str
    scene_no: int = Field(ge=1)
    title: str
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=0)
    source_text: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)
    script_version_id: str
    source_artifact_ids: List[str] = Field(min_length=1)
    schema_version: Literal["materials.scene.v1"]


class NamedMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_id: str
    name: str = Field(min_length=1)
    normalized_name: str = Field(min_length=1)
    scene_ids: List[str] = Field(min_length=1)
    fact_ids: List[str] = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)
    source_value_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_artifact_ids: List[str] = Field(min_length=1)
    schema_version: Literal["materials.character.v1", "materials.location.v1", "materials.prop.v1"]


class ShotMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str
    shot_id: str
    shot_type: str = Field(min_length=1)
    duration_hint: str = Field(min_length=1)
    location: str = Field(min_length=1)
    characters: List[str]
    action: str = Field(min_length=1)
    camera: str = Field(min_length=1)
    dialogue_or_voiceover: str
    visual_intent: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)
    script_version_id: str
    source_artifact_ids: List[str] = Field(min_length=1)
    schema_version: Literal["materials.shot.v1"]


class MaterialsProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["materials.v1"]
    projection_version: Literal["materials-projection.v1"]
    source: MaterialsSourceInfo
    scenes: List[SceneMaterial]
    characters: List[NamedMaterial]
    locations: List[NamedMaterial]
    props: List[NamedMaterial]
    shots: List[ShotMaterial]


_NAMED_KINDS = {"character", "location", "prop"}
_FACT_KINDS = _NAMED_KINDS | {"action", "dialogue"}
_REQUIRED_ARTIFACT_KEYS = {"scene_index", "facts", "storyboard"}


def _fail(code: str, message: str) -> MaterialsProjectionError:
    return MaterialsProjectionError(code, message)


def _normalize(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()
    return re.sub(r"\s+", " ", normalized)


def _material_id(script_version_id: str, kind: str, normalized_name: str) -> str:
    return stable_id("material", "materials.v1", script_version_id, kind, normalized_name)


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
    if not isinstance(value, str) or not value:
        raise _fail("schema_validation_failed", f"{label}.{key} must be a non-empty string")
    return value


def _string_list(item: Mapping[str, Any], key: str, label: str) -> List[str]:
    value = item.get(key)
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(entry, str) for entry in value)
    ):
        raise _fail("schema_validation_failed", f"{label}.{key} must be a non-empty string array")
    return list(value)


def _evidence_map(source: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    evidence_by_id: Dict[str, Mapping[str, Any]] = {}
    for evidence in _items(source.get("evidence"), "evidence"):
        evidence_id = _text(evidence, "evidence_id", "evidence")
        if evidence_id in evidence_by_id:
            raise _fail("schema_validation_failed", "Evidence IDs must be unique")
        evidence_by_id[evidence_id] = evidence
    return evidence_by_id


def _scene_order(source: Mapping[str, Any]) -> Dict[str, int]:
    return {
        _text(scene, "scene_id", "scene"): scene["scene_no"]
        for scene in _items(source.get("scenes"), "scenes")
    }


def _validate_source_lineage(
    source: Mapping[str, Any],
) -> Tuple[
    Dict[str, Mapping[str, Any]],
    List[Mapping[str, Any]],
    List[Mapping[str, Any]],
    List[Mapping[str, Any]],
    Dict[str, str],
]:
    status = source.get("status")
    if status != "completed":
        raise _fail("materials_projection_not_ready", "source Run is not completed")

    source_text = _text(source, "source_text", "source")
    script_version_id = _text(source, "script_version_id", "source")
    run_id = _text(source, "run_id", "source")
    if source.get("source_hash") != content_hash(source_text):
        raise _fail("materials_projection_invalid", "source hash does not match text")

    artifact_ids = _mapping(source.get("artifact_ids"), "artifact_ids")
    if set(artifact_ids) != _REQUIRED_ARTIFACT_KEYS:
        raise _fail("artifact_lineage_invalid", "source Artifact keys are incomplete or unknown")
    normalized_artifact_ids: Dict[str, str] = {}
    for key, value in artifact_ids.items():
        if not isinstance(value, str) or not value:
            raise _fail("artifact_lineage_invalid", f"artifact_ids.{key} is invalid")
        normalized_artifact_ids[key] = value

    artifact_run_ids = _mapping(source.get("artifact_run_ids"), "artifact_run_ids")
    for artifact_id in normalized_artifact_ids.values():
        if artifact_run_ids.get(artifact_id) != run_id:
            raise _fail("artifact_lineage_invalid", "Artifact belongs to another Run")

    evidence_by_id = _evidence_map(source)
    scenes = _items(source.get("scenes"), "scenes")
    facts = _items(source.get("facts"), "facts")
    shots = _items(source.get("shots"), "shots")
    scene_ids = {_text(scene, "scene_id", "scene") for scene in scenes}

    for evidence in evidence_by_id.values():
        evidence_script_id = _text(evidence, "script_version_id", "evidence")
        evidence_scene_id = _text(evidence, "scene_id", "evidence")
        start = evidence.get("source_start")
        end = evidence.get("source_end")
        if evidence_script_id != script_version_id:
            raise _fail("evidence_missing", "Evidence belongs to another ScriptVersion")
        if evidence_scene_id not in scene_ids:
            raise _fail("evidence_missing", "Evidence belongs to an unknown Scene")
        if not isinstance(start, int) or not isinstance(end, int) or end < start:
            raise _fail("schema_validation_failed", "Evidence range is invalid")
        if source_text[start:end] != _text(evidence, "source_text", "evidence"):
            raise _fail("evidence_missing", "Evidence range does not match source text")

    for scene in scenes:
        scene_id = _text(scene, "scene_id", "scene")
        if scene.get("script_version_id") != script_version_id:
            raise _fail("materials_projection_invalid", "Scene belongs to another version")
        if not isinstance(scene.get("scene_no"), int) or scene["scene_no"] < 1:
            raise _fail("schema_validation_failed", "Scene number is invalid")
        start = scene.get("source_start")
        end = scene.get("source_end")
        if not isinstance(start, int) or not isinstance(end, int) or end < start:
            raise _fail("schema_validation_failed", "Scene range is invalid")
        if source_text[start:end] != _text(scene, "source_text", "scene"):
            raise _fail("evidence_missing", "Scene range does not match source text")
        scene_evidence = _string_list(scene, "evidence_ids", "scene")
        if not set(scene_evidence).issubset(evidence_by_id):
            raise _fail("evidence_missing", f"Scene {scene_id} references unknown Evidence")

    for fact in facts:
        fact_id = _text(fact, "fact_id", "fact")
        if fact.get("script_version_id") != script_version_id:
            raise _fail(
                "materials_projection_invalid", f"Fact {fact_id} belongs to another version"
            )
        kind = fact.get("kind")
        if kind not in _FACT_KINDS:
            raise _fail("schema_validation_failed", f"Fact {fact_id} kind is not supported")
        fact_evidence_ids = _string_list(fact, "evidence_ids", "fact")
        fact_scene_id = fact.get("scene_id")
        if fact_scene_id is not None and fact_scene_id not in scene_ids:
            raise _fail(
                "materials_projection_invalid", f"Fact {fact_id} belongs to an unknown Scene"
            )
        fact_evidence = []
        for evidence_id in fact_evidence_ids:
            evidence = evidence_by_id.get(evidence_id)
            if evidence is None:
                raise _fail("evidence_missing", f"Fact {fact_id} references unknown Evidence")
            fact_evidence.append(evidence)
        evidence_scene_ids = {item["scene_id"] for item in fact_evidence}
        if fact_scene_id is not None and evidence_scene_ids != {fact_scene_id}:
            raise _fail("evidence_missing", f"Fact {fact_id} Evidence crosses Scene boundary")
        if fact_scene_id is None and len(evidence_scene_ids) != 1:
            raise _fail("evidence_missing", f"Fact {fact_id} cannot resolve one Scene")
        if kind in _NAMED_KINDS:
            value = _text(fact, "value", "fact")
            if not any(
                _normalize(value) in _normalize(item["source_text"]) for item in fact_evidence
            ):
                raise _fail("evidence_missing", f"Fact {fact_id} is not supported by its Evidence")

    seen_shot_ids = set()
    for shot in shots:
        shot_id = _text(shot, "shot_id", "shot")
        if shot_id in seen_shot_ids:
            raise _fail("schema_validation_failed", "Shot IDs must be unique")
        seen_shot_ids.add(shot_id)
        if shot.get("script_version_id") != script_version_id:
            raise _fail(
                "materials_projection_invalid", f"Shot {shot_id} belongs to another version"
            )
        if shot.get("scene_id") not in scene_ids:
            raise _fail(
                "materials_projection_invalid", f"Shot {shot_id} belongs to an unknown Scene"
            )
        shot_evidence = _string_list(shot, "evidence_ids", "shot")
        if not set(shot_evidence).issubset(evidence_by_id):
            raise _fail("evidence_missing", f"Shot {shot_id} references unknown Evidence")

    return evidence_by_id, scenes, facts, shots, normalized_artifact_ids


def _projection_hash(payload: Mapping[str, Any]) -> str:
    canonical = dict(payload)
    canonical_source = dict(canonical["source"])
    canonical_source.pop("projection_hash", None)
    canonical["source"] = canonical_source
    return content_hash(canonical)


def _build_payload(source: Mapping[str, Any]) -> Dict[str, Any]:
    evidence_by_id, source_scenes, source_facts, source_shots, artifact_ids = (
        _validate_source_lineage(source)
    )
    script_version_id = _text(source, "script_version_id", "source")
    scene_order = {_text(scene, "scene_id", "scene"): scene["scene_no"] for scene in source_scenes}

    scenes = []
    for scene in sorted(source_scenes, key=lambda item: item["scene_no"]):
        scenes.append(
            {
                "scene_id": scene["scene_id"],
                "scene_no": scene["scene_no"],
                "title": _text(scene, "title", "scene"),
                "source_start": scene["source_start"],
                "source_end": scene["source_end"],
                "source_text": scene["source_text"],
                "evidence_ids": list(scene["evidence_ids"]),
                "script_version_id": script_version_id,
                "source_artifact_ids": [artifact_ids["scene_index"]],
                "schema_version": "materials.scene.v1",
            }
        )

    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for fact in source_facts:
        kind = fact["kind"]
        if kind not in _NAMED_KINDS:
            continue
        normalized_name = _normalize(_text(fact, "value", "fact"))
        key = (kind, normalized_name)
        entry = grouped.setdefault(
            key,
            {
                "material_id": _material_id(script_version_id, kind, normalized_name),
                "name": fact["value"],
                "normalized_name": normalized_name,
                "scene_ids": [],
                "fact_ids": [],
                "evidence_ids": [],
                "source_value_hash": content_hash(
                    {"kind": kind, "normalized_name": normalized_name}
                ),
                "source_artifact_ids": [artifact_ids["facts"]],
                "schema_version": f"materials.{kind}.v1",
            },
        )
        fact_scene_id = fact.get("scene_id")
        if fact_scene_id is None:
            fact_scene_id = next(
                evidence_by_id[evidence_id]["scene_id"] for evidence_id in fact["evidence_ids"]
            )
        if fact_scene_id not in entry["scene_ids"]:
            entry["scene_ids"].append(fact_scene_id)
        if fact["fact_id"] not in entry["fact_ids"]:
            entry["fact_ids"].append(fact["fact_id"])
        for evidence_id in fact["evidence_ids"]:
            if evidence_id not in entry["evidence_ids"]:
                entry["evidence_ids"].append(evidence_id)

    named = sorted(
        grouped.values(),
        key=lambda item: (
            scene_order[item["scene_ids"][0]],
            item["normalized_name"],
            item["material_id"],
        ),
    )
    for item in named:
        item["scene_ids"].sort(key=lambda scene_id: scene_order[scene_id])
        item["evidence_ids"].sort(
            key=lambda evidence_id: (
                scene_order[evidence_by_id[evidence_id]["scene_id"]],
                evidence_id,
            )
        )

    shot_order = {shot["shot_id"]: index for index, shot in enumerate(source_shots)}
    shots = []
    for shot in source_shots:
        shots.append(
            {
                "scene_id": shot["scene_id"],
                "shot_id": shot["shot_id"],
                "shot_type": _text(shot, "shot_type", "shot"),
                "duration_hint": _text(shot, "duration_hint", "shot"),
                "location": _text(shot, "location", "shot"),
                "characters": list(shot.get("characters", [])),
                "action": _text(shot, "action", "shot"),
                "camera": _text(shot, "camera", "shot"),
                "dialogue_or_voiceover": shot.get("dialogue_or_voiceover", ""),
                "visual_intent": _text(shot, "visual_intent", "shot"),
                "evidence_ids": list(shot["evidence_ids"]),
                "script_version_id": script_version_id,
                "source_artifact_ids": [artifact_ids["storyboard"]],
                "schema_version": "materials.shot.v1",
            }
        )
    shots.sort(key=lambda item: (scene_order[item["scene_id"]], shot_order[item["shot_id"]]))

    payload: Dict[str, Any] = {
        "schema_version": "materials.v1",
        "projection_version": "materials-projection.v1",
        "source": {
            "run_id": _text(source, "run_id", "source"),
            "project_id": _text(source, "project_id", "source"),
            "script_version_id": script_version_id,
            "workflow_version": _text(source, "workflow_version", "source"),
            "source_hash": source["source_hash"],
            "artifact_ids": artifact_ids,
            "projection_hash": "0" * 64,
            "status": "ready",
        },
        "scenes": scenes,
        "characters": [
            item for item in named if item["schema_version"] == "materials.character.v1"
        ],
        "locations": [item for item in named if item["schema_version"] == "materials.location.v1"],
        "props": [item for item in named if item["schema_version"] == "materials.prop.v1"],
        "shots": shots,
    }
    payload["source"]["projection_hash"] = _projection_hash(payload)
    return payload


def _validate_output_lineage(source: Mapping[str, Any], projection: MaterialsProjection) -> None:
    evidence_by_id, source_scenes, source_facts, source_shots, artifact_ids = (
        _validate_source_lineage(source)
    )
    if projection.source.script_version_id != source["script_version_id"]:
        raise _fail("materials_projection_invalid", "projection version mismatch")
    if projection.source.source_hash != source["source_hash"]:
        raise _fail("materials_projection_invalid", "projection source hash is stale")
    if projection.source.projection_hash != _projection_hash(projection.model_dump(mode="json")):
        raise _fail("materials_projection_invalid", "projection hash is not deterministic")

    def validate_evidence(evidence_ids: Iterable[str]) -> None:
        for evidence_id in evidence_ids:
            evidence = evidence_by_id.get(evidence_id)
            if evidence is None or evidence["script_version_id"] != source["script_version_id"]:
                raise _fail("evidence_missing", "projection references invalid Evidence")
            start = evidence["source_start"]
            end = evidence["source_end"]
            if source["source_text"][start:end] != evidence["source_text"]:
                raise _fail("evidence_missing", "projection Evidence range is invalid")

    expected_scene_ids = {scene["scene_id"] for scene in source_scenes}
    projected_scene_ids = {scene.scene_id for scene in projection.scenes}
    if projected_scene_ids != expected_scene_ids:
        raise _fail("materials_projection_invalid", "projection Scene set is incomplete")
    for scene in projection.scenes:
        validate_evidence(scene.evidence_ids)
        if scene.source_artifact_ids != [artifact_ids["scene_index"]]:
            raise _fail("artifact_lineage_invalid", "Scene source Artifact is invalid")

    fact_by_id = {fact["fact_id"]: fact for fact in source_facts}
    expected_named: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for fact in source_facts:
        if fact["kind"] in _NAMED_KINDS:
            key = (fact["kind"], _normalize(fact["value"]))
            expected_named.setdefault(key, {"facts": [], "evidence_ids": set()})
            expected_named[key]["facts"].append(fact)
            expected_named[key]["evidence_ids"].update(fact["evidence_ids"])

    for kind, records in (
        ("character", projection.characters),
        ("location", projection.locations),
        ("prop", projection.props),
    ):
        for record in records:
            key = (kind, record.normalized_name)
            expected = expected_named.get(key)
            if expected is None:
                raise _fail(
                    "materials_projection_invalid", "projection contains an invented material"
                )
            if record.material_id != _material_id(source["script_version_id"], *key):
                raise _fail("materials_projection_invalid", "material ID is not stable")
            if record.source_artifact_ids != [artifact_ids["facts"]]:
                raise _fail("artifact_lineage_invalid", "Named material source is invalid")
            expected_fact_ids = [fact["fact_id"] for fact in expected["facts"]]
            if record.fact_ids != expected_fact_ids:
                raise _fail("materials_projection_invalid", "Fact lineage order or set changed")
            if set(record.evidence_ids) != expected["evidence_ids"]:
                raise _fail("evidence_missing", "Named material Evidence set is incomplete")
            if any(fact_by_id[fact_id]["kind"] != kind for fact_id in record.fact_ids):
                raise _fail("materials_projection_invalid", "Named material Fact kind mismatch")
            validate_evidence(record.evidence_ids)

    expected_shot_ids = {shot["shot_id"] for shot in source_shots}
    projected_shot_ids = {shot.shot_id for shot in projection.shots}
    if projected_shot_ids != expected_shot_ids:
        raise _fail("materials_projection_invalid", "projection Shot set is incomplete")
    source_shot_by_id = {shot["shot_id"]: shot for shot in source_shots}
    comparable_shot_fields = (
        "scene_id",
        "shot_type",
        "duration_hint",
        "location",
        "characters",
        "action",
        "camera",
        "dialogue_or_voiceover",
        "visual_intent",
        "evidence_ids",
        "script_version_id",
    )
    for shot in projection.shots:
        source_shot = source_shot_by_id[shot.shot_id]
        if shot.source_artifact_ids != [artifact_ids["storyboard"]]:
            raise _fail("artifact_lineage_invalid", "Shot source Artifact is invalid")
        for field in comparable_shot_fields:
            if getattr(shot, field) != source_shot.get(field):
                raise _fail("materials_projection_invalid", f"Shot field {field} was changed")
        validate_evidence(shot.evidence_ids)


def project_materials(source: Mapping[str, Any]) -> MaterialsProjection:
    """Build a deterministic, validated projection from one completed Run."""

    if not isinstance(source, Mapping):
        raise _fail("schema_validation_failed", "projection source must be an object")
    payload = _build_payload(source)
    try:
        projection = MaterialsProjection.model_validate(payload)
    except ValidationError as exc:
        raise _fail("schema_validation_failed", "materials.v1 validation failed") from exc
    _validate_output_lineage(source, projection)
    return projection


def validate_materials_projection(
    source: Mapping[str, Any], projection: Mapping[str, Any]
) -> MaterialsProjection:
    """Validate an existing materials payload against its Run source."""

    if not isinstance(projection, Mapping):
        raise _fail("schema_validation_failed", "projection must be an object")
    try:
        parsed = MaterialsProjection.model_validate(projection)
    except ValidationError as exc:
        raise _fail("schema_validation_failed", "materials.v1 validation failed") from exc
    _validate_output_lineage(source, parsed)
    return parsed
