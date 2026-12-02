"""O8-L3 C0-C2 executable Contract oracle.

This gate deliberately does not import a production materials projector: that
module does not exist yet. The deterministic builder below is a small,
test-only oracle that fixes the schema, identity, evidence, and artifact
lineage rules before production implementation starts.
"""

from __future__ import annotations

import re
import unicodedata
from copy import deepcopy
from typing import Any, Dict, Iterable, List, Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent_platform.domain import content_hash, stable_id

SCRIPT_VERSION_ID = "script-version-o8-l3-fixture"
RUN_ID = "run-o8-l3-fixture"
PROJECT_ID = "project-o8-l3-fixture"
WORKFLOW_VERSION = "workflow_script_to_storyboard_v1"
SCENE_INDEX_ARTIFACT = "artifact-o8-l3-scene-index"
FACTS_ARTIFACT = "artifact-o8-l3-facts"
STORYBOARD_ARTIFACT = "artifact-o8-l3-storyboard"


class ContractError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class _Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    project_id: str
    script_version_id: str
    workflow_version: str
    source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    artifact_ids: Dict[str, str]
    projection_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    status: Literal["ready"]


class _Scene(BaseModel):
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
    schema_version: str


class _NamedMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_id: str
    name: str = Field(min_length=1)
    normalized_name: str = Field(min_length=1)
    scene_ids: List[str] = Field(min_length=1)
    fact_ids: List[str] = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)
    source_value_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_artifact_ids: List[str] = Field(min_length=1)
    schema_version: str


class _Shot(BaseModel):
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
    schema_version: str


class _MaterialsProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["materials.v1"]
    projection_version: Literal["materials-projection.v1"]
    source: _Source
    scenes: List[_Scene]
    characters: List[_NamedMaterial]
    locations: List[_NamedMaterial]
    props: List[_NamedMaterial]
    shots: List[_Shot]


def _normalize(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()
    return re.sub(r"\s+", " ", normalized)


def _material_id(script_version_id: str, kind: str, normalized_name: str) -> str:
    return stable_id("material", "materials.v1", script_version_id, kind, normalized_name)


def _scene_bounds(script: str) -> tuple[int, int, int]:
    second_start = script.index("SCENE 2")
    first_end = second_start - 2
    return first_end, second_start, len(script)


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
    first_end, second_start, script_end = _scene_bounds(script)
    scene_texts = [script[:first_end], script[second_start:script_end]]
    scene_ids = ["scene-o8-l3-1", "scene-o8-l3-2"]
    evidence_ids = ["evidence-o8-l3-1", "evidence-o8-l3-2"]

    evidence = [
        {
            "evidence_id": evidence_ids[0],
            "script_version_id": SCRIPT_VERSION_ID,
            "scene_id": scene_ids[0],
            "source_start": 0,
            "source_end": first_end,
            "source_text": scene_texts[0],
        },
        {
            "evidence_id": evidence_ids[1],
            "script_version_id": SCRIPT_VERSION_ID,
            "scene_id": scene_ids[1],
            "source_start": second_start,
            "source_end": script_end,
            "source_text": scene_texts[1],
        },
    ]
    scenes = [
        {
            "scene_id": scene_ids[0],
            "scene_no": 1,
            "title": "SCENE 1: Studio",
            "source_start": 0,
            "source_end": first_end,
            "source_text": scene_texts[0],
            "evidence_ids": [evidence_ids[0]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "scene_id": scene_ids[1],
            "scene_no": 2,
            "title": "SCENE 2: Street",
            "source_start": second_start,
            "source_end": script_end,
            "source_text": scene_texts[1],
            "evidence_ids": [evidence_ids[1]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
    ]
    facts = [
        {
            "fact_id": "fact-o8-l3-character-1",
            "scene_id": scene_ids[0],
            "kind": "character",
            "value": "Lina",
            "evidence_ids": [evidence_ids[0]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-location-1",
            "scene_id": scene_ids[0],
            "kind": "location",
            "value": "Studio",
            "evidence_ids": [evidence_ids[0]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-prop-1",
            "scene_id": scene_ids[0],
            "kind": "prop",
            "value": "Ticket",
            "evidence_ids": [evidence_ids[0]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-character-2",
            "scene_id": scene_ids[1],
            "kind": "character",
            "value": "Ｌｉｎａ",
            "evidence_ids": [evidence_ids[1]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-location-2",
            "scene_id": scene_ids[1],
            "kind": "location",
            "value": "Street",
            "evidence_ids": [evidence_ids[1]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "fact_id": "fact-o8-l3-prop-2",
            "scene_id": scene_ids[1],
            "kind": "prop",
            "value": "Umbrella",
            "evidence_ids": [evidence_ids[1]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
    ]
    shots = [
        {
            "scene_id": scene_ids[0],
            "shot_id": "shot-o8-l3-1",
            "shot_type": "medium",
            "duration_hint": "3-5s",
            "location": "Studio",
            "characters": ["Lina"],
            "action": "Lina holds the ticket",
            "camera": "locked medium shot",
            "dialogue_or_voiceover": "I will try again.",
            "visual_intent": "show the decision to continue",
            "evidence_ids": [evidence_ids[0]],
            "script_version_id": SCRIPT_VERSION_ID,
        },
        {
            "scene_id": scene_ids[1],
            "shot_id": "shot-o8-l3-2",
            "shot_type": "wide",
            "duration_hint": "4-6s",
            "location": "Street",
            "characters": ["Ｌｉｎａ"],
            "action": "Ｌｉｎａ walks into the rain",
            "camera": "slow follow",
            "dialogue_or_voiceover": "",
            "visual_intent": "establish the rainy street",
            "evidence_ids": [evidence_ids[1]],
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


def _evidence_map(source: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {item["evidence_id"]: item for item in source["evidence"]}


def _scene_order(source: Dict[str, Any]) -> Dict[str, int]:
    return {item["scene_id"]: item["scene_no"] for item in source["scenes"]}


def _validate_source_lineage(source: Dict[str, Any]) -> None:
    if source["status"] != "completed":
        raise ContractError("materials_projection_not_ready", "source Run is not completed")
    if source["source_hash"] != content_hash(source["source_text"]):
        raise ContractError("materials_projection_invalid", "source hash does not match text")

    evidence_by_id = _evidence_map(source)
    scene_ids = {item["scene_id"] for item in source["scenes"]}
    for evidence in source["evidence"]:
        if evidence["script_version_id"] != source["script_version_id"]:
            raise ContractError("evidence_missing", "Evidence belongs to another ScriptVersion")
        if evidence["scene_id"] not in scene_ids:
            raise ContractError("evidence_missing", "Evidence belongs to an unknown Scene")
        if (
            source["source_text"][evidence["source_start"] : evidence["source_end"]]
            != evidence["source_text"]
        ):
            raise ContractError("evidence_missing", "Evidence range does not match source text")

    for artifact_id in source["artifact_ids"].values():
        if source["artifact_run_ids"].get(artifact_id) != source["run_id"]:
            raise ContractError("artifact_lineage_invalid", "Artifact belongs to another Run")

    for scene in source["scenes"]:
        if scene["script_version_id"] != source["script_version_id"]:
            raise ContractError("materials_projection_invalid", "Scene belongs to another version")
        if (
            source["source_text"][scene["source_start"] : scene["source_end"]]
            != scene["source_text"]
        ):
            raise ContractError("evidence_missing", "Scene range does not match source text")
        if not set(scene["evidence_ids"]).issubset(evidence_by_id):
            raise ContractError("evidence_missing", "Scene references unknown Evidence")

    for fact in source["facts"]:
        if fact["script_version_id"] != source["script_version_id"]:
            raise ContractError("materials_projection_invalid", "Fact belongs to another version")
        if fact["kind"] not in {"character", "location", "prop", "action", "dialogue"}:
            raise ContractError("schema_validation_failed", "Fact kind is not supported")
        if fact["scene_id"] not in scene_ids:
            raise ContractError("materials_projection_invalid", "Fact belongs to an unknown Scene")
        fact_evidence = [evidence_by_id.get(item) for item in fact["evidence_ids"]]
        if any(item is None for item in fact_evidence):
            raise ContractError("evidence_missing", "Fact references unknown Evidence")
        if any(item["scene_id"] != fact["scene_id"] for item in fact_evidence if item is not None):
            raise ContractError("evidence_missing", "Fact Evidence crosses Scene boundary")
        if fact["kind"] in {"character", "location", "prop"} and not any(
            _normalize(fact["value"]) in _normalize(item["source_text"])
            for item in fact_evidence
            if item is not None
        ):
            raise ContractError("evidence_missing", "Named Fact is not supported by its Evidence")

    for shot in source["shots"]:
        if shot["script_version_id"] != source["script_version_id"]:
            raise ContractError("materials_projection_invalid", "Shot belongs to another version")
        if shot["scene_id"] not in scene_ids:
            raise ContractError("materials_projection_invalid", "Shot belongs to an unknown Scene")
        if not set(shot["evidence_ids"]).issubset(evidence_by_id):
            raise ContractError("evidence_missing", "Shot references unknown Evidence")


def _projection_hash(payload: Dict[str, Any]) -> str:
    canonical = deepcopy(payload)
    canonical["source"] = dict(canonical["source"])
    canonical["source"].pop("projection_hash")
    return content_hash(canonical)


def _build_projection(source: Dict[str, Any]) -> Dict[str, Any]:
    _validate_source_lineage(source)
    evidence_by_id = _evidence_map(source)
    scene_order = _scene_order(source)
    artifact_ids = source["artifact_ids"]

    scenes = []
    for scene in sorted(source["scenes"], key=lambda item: item["scene_no"]):
        scenes.append(
            {
                **{key: scene[key] for key in scene if key != "source_artifact_ids"},
                "source_artifact_ids": [artifact_ids["scene_index"]],
                "schema_version": "materials.scene.v1",
            }
        )

    grouped: Dict[tuple[str, str], Dict[str, Any]] = {}
    for fact in source["facts"]:
        if fact["kind"] not in {"character", "location", "prop"}:
            continue
        normalized_name = _normalize(fact["value"])
        key = (fact["kind"], normalized_name)
        entry = grouped.setdefault(
            key,
            {
                "material_id": _material_id(source["script_version_id"], *key),
                "name": fact["value"],
                "normalized_name": normalized_name,
                "scene_ids": [],
                "fact_ids": [],
                "evidence_ids": [],
                "source_value_hash": content_hash(
                    {"kind": fact["kind"], "normalized_name": normalized_name}
                ),
                "source_artifact_ids": [artifact_ids["facts"]],
                "schema_version": f"materials.{fact['kind']}.v1",
            },
        )
        if fact["scene_id"] not in entry["scene_ids"]:
            entry["scene_ids"].append(fact["scene_id"])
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

    shots = []
    for shot in source["shots"]:
        shots.append(
            {
                **{
                    key: shot[key]
                    for key in (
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
                        "script_version_id",
                    )
                },
                "source_artifact_ids": [artifact_ids["storyboard"]],
                "schema_version": "materials.shot.v1",
            }
        )
    shots.sort(key=lambda item: (scene_order[item["scene_id"]], item["shot_id"]))

    payload: Dict[str, Any] = {
        "schema_version": "materials.v1",
        "projection_version": "materials-projection.v1",
        "source": {
            "run_id": source["run_id"],
            "project_id": source["project_id"],
            "script_version_id": source["script_version_id"],
            "workflow_version": source["workflow_version"],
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
    return _MaterialsProjection.model_validate(payload).model_dump(mode="json")


def _validate_projection(source: Dict[str, Any], projection: Dict[str, Any]) -> None:
    parsed = _MaterialsProjection.model_validate(projection)
    if parsed.source.projection_hash != _projection_hash(projection):
        raise ContractError("materials_projection_invalid", "projection hash is not deterministic")
    if parsed.source.source_hash != content_hash(source["source_text"]):
        raise ContractError("materials_projection_invalid", "source hash is not current")
    if parsed.source.script_version_id != source["script_version_id"]:
        raise ContractError("materials_projection_invalid", "projection version mismatch")

    evidence_by_id = _evidence_map(source)
    fact_by_id = {item["fact_id"]: item for item in source["facts"]}
    shot_by_id = {item["shot_id"]: item for item in source["shots"]}
    allowed_artifacts = set(source["artifact_ids"].values())

    def validate_evidence(evidence_ids: Iterable[str]) -> None:
        for evidence_id in evidence_ids:
            evidence = evidence_by_id.get(evidence_id)
            if evidence is None or evidence["script_version_id"] != source["script_version_id"]:
                raise ContractError("evidence_missing", "projection references invalid Evidence")
            if (
                source["source_text"][evidence["source_start"] : evidence["source_end"]]
                != evidence["source_text"]
            ):
                raise ContractError("evidence_missing", "projection Evidence range is invalid")

    for scene in parsed.scenes:
        validate_evidence(scene.evidence_ids)
        if set(scene.source_artifact_ids) != {source["artifact_ids"]["scene_index"]}:
            raise ContractError("artifact_lineage_invalid", "Scene source Artifact is invalid")

    for kind, records in (
        ("character", parsed.characters),
        ("location", parsed.locations),
        ("prop", parsed.props),
    ):
        for record in records:
            expected_id = _material_id(source["script_version_id"], kind, record.normalized_name)
            if record.material_id != expected_id:
                raise ContractError("materials_projection_invalid", "material ID is not stable")
            if set(record.source_artifact_ids) != {source["artifact_ids"]["facts"]}:
                raise ContractError("artifact_lineage_invalid", "Named material source is invalid")
            referenced_facts = [fact_by_id.get(fact_id) for fact_id in record.fact_ids]
            if any(fact is None for fact in referenced_facts):
                raise ContractError("evidence_missing", "Named material references unknown Fact")
            typed_facts = [fact for fact in referenced_facts if fact is not None]
            if any(fact["kind"] != kind for fact in typed_facts):
                raise ContractError(
                    "materials_projection_invalid", "Named material Fact kind mismatch"
                )
            if any(_normalize(fact["value"]) != record.normalized_name for fact in typed_facts):
                raise ContractError(
                    "materials_projection_invalid", "Named material value was invented"
                )
            expected_evidence = {
                evidence_id for fact in typed_facts for evidence_id in fact["evidence_ids"]
            }
            if set(record.evidence_ids) != expected_evidence:
                raise ContractError("evidence_missing", "Named material Evidence set is incomplete")
            validate_evidence(record.evidence_ids)

    for shot in parsed.shots:
        source_shot = shot_by_id.get(shot.shot_id)
        if source_shot is None:
            raise ContractError("materials_projection_invalid", "Shot is not from final Storyboard")
        if shot.source_artifact_ids != [source["artifact_ids"]["storyboard"]]:
            raise ContractError("artifact_lineage_invalid", "Shot source Artifact is invalid")
        if shot.evidence_ids != source_shot["evidence_ids"]:
            raise ContractError("evidence_missing", "Shot Evidence was changed")
        validate_evidence(shot.evidence_ids)

    for source_artifact in (
        artifact_id
        for record in parsed.model_dump().values()
        if isinstance(record, list)
        for item in record
        for artifact_id in item.get("source_artifact_ids", [])
    ):
        if source_artifact not in allowed_artifacts:
            raise ContractError(
                "artifact_lineage_invalid", "projection contains an unknown Artifact"
            )


O8_L3_API = "GET /api/v1/runs/{run_id}/materials"


def test_o8_l3_c0_is_a_single_read_only_surface_and_builder_has_no_mutation() -> None:
    assert O8_L3_API.startswith("GET ")
    assert not O8_L3_API.startswith(("POST ", "PATCH ", "PUT ", "DELETE "))
    source = _source_fixture()
    original = deepcopy(source)

    _build_projection(source)

    assert source == original
    assert "model_calls" not in source
    assert "external_calls" not in source


def test_o8_l3_c1_schema_stable_ids_and_projection_hash_are_deterministic() -> None:
    source = _source_fixture()
    first = _build_projection(source)
    second = _build_projection(source)

    assert first == second
    assert first["source"]["projection_hash"] == second["source"]["projection_hash"]
    assert len(first["characters"]) == 1
    assert first["characters"][0]["name"] == "Lina"
    assert first["characters"][0]["scene_ids"] == ["scene-o8-l3-1", "scene-o8-l3-2"]
    assert len(first["locations"]) == 2
    assert len(first["props"]) == 2

    with pytest.raises(ValidationError):
        _MaterialsProjection.model_validate({**first, "unexpected": True})

    rebound = _source_fixture()
    rebound["script_version_id"] = "script-version-o8-l3-other"
    for collection in (rebound["evidence"], rebound["scenes"], rebound["facts"], rebound["shots"]):
        for item in collection:
            item["script_version_id"] = rebound["script_version_id"]
    rebound_projection = _build_projection(rebound)
    assert (
        rebound_projection["characters"][0]["material_id"] != first["characters"][0]["material_id"]
    )


def test_o8_l3_c2_validates_evidence_ranges_and_artifact_lineage() -> None:
    source = _source_fixture()
    projection = _build_projection(source)

    _validate_projection(source, projection)
    for collection in ("scenes", "characters", "locations", "props", "shots"):
        for record in projection[collection]:
            assert record["evidence_ids"]
            assert record["source_artifact_ids"]

    bad_range = _source_fixture()
    bad_range["evidence"][0]["source_text"] = "invented source"
    with pytest.raises(ContractError, match="Evidence range") as range_error:
        _build_projection(bad_range)
    assert range_error.value.code == "evidence_missing"

    bad_version = _source_fixture()
    bad_version["evidence"][0]["script_version_id"] = "script-version-foreign"
    with pytest.raises(ContractError, match="another ScriptVersion") as version_error:
        _build_projection(bad_version)
    assert version_error.value.code == "evidence_missing"

    bad_artifact = _source_fixture()
    bad_artifact["artifact_run_ids"][FACTS_ARTIFACT] = "run-foreign"
    with pytest.raises(ContractError, match="another Run") as artifact_error:
        _build_projection(bad_artifact)
    assert artifact_error.value.code == "artifact_lineage_invalid"

    invented_fact = _source_fixture()
    invented_fact["facts"][0]["value"] = "Invented Character"
    with pytest.raises(ContractError, match="not supported") as value_error:
        _build_projection(invented_fact)
    assert value_error.value.code == "evidence_missing"
