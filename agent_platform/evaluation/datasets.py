from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, List, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..domain import canonical_json, content_hash, stable_id


class EvaluationContractError(ValueError):
    """Raised when a dataset cannot be used as a public evaluation contract."""


_VERSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
_IDENTIFIER_PATTERN = r"^[a-z0-9][a-z0-9_.-]*$"
_ABSOLUTE_PATH_PATTERN = re.compile(
    r"(?i)(?:[a-z]:[\\/]|^\\\\|(?:^|[\s\"'(])/(?:[^\s/]+(?:[\\/][^\s]*)?))"
)
_SECRET_PATTERN = re.compile(
    r"(?i)(?:api[_ -]?key|secret[_ -]?key|password|access[_ -]?key|"
    r"authorization\s*:\s*bearer|-----begin [^-]+ private key-----|"
    r"sk-[a-z0-9]{8,}|akia[0-9a-z]{16})"
)

_SHOT_FIELDS = {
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
}


def _validate_public_string(value: str, *, path: str) -> None:
    if _ABSOLUTE_PATH_PATTERN.search(value):
        raise EvaluationContractError(f"absolute paths are not allowed in evaluation data: {path}")
    if _SECRET_PATTERN.search(value):
        raise EvaluationContractError(
            f"secret-like content is not allowed in evaluation data: {path}"
        )


def _validate_public_values(value: Any, *, path: str = "payload") -> None:
    if isinstance(value, str):
        _validate_public_string(value, path=path)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            _validate_public_values(item, path=f"{path}.{key}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_public_values(item, path=f"{path}[{index}]")


class EvalSource(BaseModel):
    """Non-sensitive provenance metadata for a golden case."""

    model_config = ConfigDict(extra="forbid")

    source_type: Literal["synthetic", "redacted_fixture"]
    source_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)


class EvalVersions(BaseModel):
    """Versions that must be held constant when a case is evaluated."""

    model_config = ConfigDict(extra="forbid")

    dataset_version: str = Field(pattern=_VERSION_PATTERN, min_length=1, max_length=80)
    model_version: str = Field(pattern=_VERSION_PATTERN, min_length=1, max_length=120)
    prompt_version: str = Field(pattern=_VERSION_PATTERN, min_length=1, max_length=120)
    schema_version: str = Field(pattern=_VERSION_PATTERN, min_length=1, max_length=120)
    parser_version: str = Field(pattern=_VERSION_PATTERN, min_length=1, max_length=120)
    workflow_version: str = Field(pattern=_VERSION_PATTERN, min_length=1, max_length=120)


class EvalScene(BaseModel):
    """Expected deterministic scene boundaries for one golden script."""

    model_config = ConfigDict(extra="forbid")

    scene_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    scene_no: int = Field(ge=1)
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=1)
    source_text: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_range(self) -> "EvalScene":
        if self.source_end <= self.source_start:
            raise ValueError("scene source_end must be greater than source_start")
        return self


class EvalEvidence(BaseModel):
    """Expected source evidence and its immutable content hash."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    scene_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=1)
    source_text: str = Field(min_length=1)
    content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_range_and_hash(self) -> "EvalEvidence":
        if self.source_end <= self.source_start:
            raise ValueError("evidence source_end must be greater than source_start")
        if self.content_hash != content_hash(self.source_text):
            raise ValueError("evidence content_hash does not match source_text")
        return self


class EvalFact(BaseModel):
    """Expected fact coverage used by a future quality scorer."""

    model_config = ConfigDict(extra="forbid")

    fact_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    scene_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    kind: Literal["character", "location", "prop", "action", "dialogue"]
    value: str = Field(min_length=1, max_length=500)
    evidence_ids: List[str] = Field(min_length=1)


class EvalShotRules(BaseModel):
    """Rules for validating future storyboard outputs without scoring them yet."""

    model_config = ConfigDict(extra="forbid")

    required_fields: List[str] = Field(min_length=1)
    minimum_shots_per_scene: int = Field(default=1, ge=1)
    evidence_required: bool = True
    allowed_shot_types: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_required_fields(self) -> "EvalShotRules":
        missing = _SHOT_FIELDS - set(self.required_fields)
        if missing:
            missing_fields = ", ".join(sorted(missing))
            raise ValueError(f"shot rules must require fields: {missing_fields}")
        if not self.evidence_required:
            raise ValueError("evaluation storyboard rules must require evidence")
        return self


class EvalCase(BaseModel):
    """A versioned, deterministic and public-safe golden evaluation case."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=200)
    script_text: str = Field(min_length=1)
    source: EvalSource
    versions: EvalVersions
    expected_scenes: List[EvalScene] = Field(min_length=1)
    expected_evidence: List[EvalEvidence] = Field(min_length=1)
    expected_facts: List[EvalFact] = Field(min_length=1)
    shot_rules: EvalShotRules
    tags: List[str] = Field(default_factory=list)

    @property
    def expected_case_id(self) -> str:
        return stable_id(
            "eval-case",
            self.source.source_type,
            self.source.source_id,
            content_hash(self.script_text),
        )

    @property
    def fingerprint(self) -> str:
        return content_hash(self.model_dump(mode="json"))

    @model_validator(mode="after")
    def validate_contract(self) -> "EvalCase":
        if self.case_id != self.expected_case_id:
            raise ValueError(
                "case_id must be the stable ID derived from source metadata and script"
            )

        scene_by_id = {scene.scene_id: scene for scene in self.expected_scenes}
        if len(scene_by_id) != len(self.expected_scenes):
            raise ValueError("expected scene IDs must be unique")
        scene_numbers = {scene.scene_no for scene in self.expected_scenes}
        if len(scene_numbers) != len(self.expected_scenes):
            raise ValueError("expected scene numbers must be unique")
        evidence_by_id = {item.evidence_id: item for item in self.expected_evidence}
        if len(evidence_by_id) != len(self.expected_evidence):
            raise ValueError("expected evidence IDs must be unique")
        fact_ids = {item.fact_id for item in self.expected_facts}
        if len(fact_ids) != len(self.expected_facts):
            raise ValueError("expected fact IDs must be unique")

        ordered_scenes = sorted(self.expected_scenes, key=lambda item: item.source_start)
        previous_end = -1
        for scene in ordered_scenes:
            if self.script_text[scene.source_start : scene.source_end] != scene.source_text:
                raise ValueError(f"scene {scene.scene_id} is not an exact script slice")
            if scene.source_end > len(self.script_text):
                raise ValueError(f"scene {scene.scene_id} exceeds script length")
            if scene.source_start < previous_end:
                raise ValueError("expected scene ranges must not overlap")
            previous_end = scene.source_end
            if scene.scene_id != stable_id(
                "eval-scene",
                self.source.source_type,
                self.source.source_id,
                scene.scene_no,
                content_hash(scene.source_text),
            ):
                raise ValueError(f"scene {scene.scene_id} is not stable for its source slice")
            if any(evidence_id not in evidence_by_id for evidence_id in scene.evidence_ids):
                raise ValueError(f"scene {scene.scene_id} references unknown evidence")

        for evidence in self.expected_evidence:
            if evidence.scene_id not in scene_by_id:
                raise ValueError(f"evidence {evidence.evidence_id} references unknown scene")
            if (
                self.script_text[evidence.source_start : evidence.source_end]
                != evidence.source_text
            ):
                raise ValueError(f"evidence {evidence.evidence_id} is not an exact script slice")
            scene = scene_by_id[evidence.scene_id]
            if not (
                scene.source_start
                <= evidence.source_start
                <= evidence.source_end
                <= scene.source_end
            ):
                raise ValueError(f"evidence {evidence.evidence_id} is outside its scene")
            if evidence.evidence_id not in scene.evidence_ids:
                raise ValueError(f"evidence {evidence.evidence_id} is not listed by its scene")

        for fact in self.expected_facts:
            if fact.scene_id not in scene_by_id:
                raise ValueError(f"fact {fact.fact_id} references unknown scene")
            if any(evidence_id not in evidence_by_id for evidence_id in fact.evidence_ids):
                raise ValueError(f"fact {fact.fact_id} references unknown evidence")
            if any(
                evidence_by_id[evidence_id].scene_id != fact.scene_id
                for evidence_id in fact.evidence_ids
            ):
                raise ValueError(f"fact {fact.fact_id} references evidence from another scene")

        _validate_public_values(self.model_dump(mode="json"))
        return self


class EvaluationDataset(BaseModel):
    """A collection of cases sharing one immutable dataset version."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    dataset_version: str = Field(pattern=_VERSION_PATTERN, min_length=1, max_length=80)
    schema_version: str = Field(default="evaluation-dataset.v1", pattern=_VERSION_PATTERN)
    cases: List[EvalCase] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_dataset(self) -> "EvaluationDataset":
        case_ids = {case.case_id for case in self.cases}
        if len(case_ids) != len(self.cases):
            raise ValueError("dataset case IDs must be unique")
        for case in self.cases:
            if case.versions.dataset_version != self.dataset_version:
                raise ValueError(f"case {case.case_id} has a different dataset version")
        _validate_public_values(self.model_dump(mode="json"))
        return self


class EvaluationReceipt(BaseModel):
    """Serializable evidence that a case contract was validated."""

    model_config = ConfigDict(extra="forbid")

    receipt_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=180)
    receipt_schema_version: str = "evaluation-receipt.v1"
    dataset_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    dataset_version: str = Field(pattern=_VERSION_PATTERN, min_length=1, max_length=80)
    case_id: str = Field(pattern=_IDENTIFIER_PATTERN, min_length=1, max_length=160)
    case_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    versions: EvalVersions
    status: Literal["contract_validated"] = "contract_validated"

    @model_validator(mode="after")
    def validate_version(self) -> "EvaluationReceipt":
        if self.dataset_version != self.versions.dataset_version:
            raise ValueError("receipt dataset_version must match versions.dataset_version")
        return self

    @classmethod
    def from_case(cls, dataset: EvaluationDataset, case: EvalCase) -> "EvaluationReceipt":
        dataset_case = next((item for item in dataset.cases if item.case_id == case.case_id), None)
        if dataset_case is None:
            raise EvaluationContractError(
                f"case {case.case_id} is not part of dataset {dataset.dataset_id}"
            )
        if dataset_case.fingerprint != case.fingerprint:
            raise EvaluationContractError(f"case {case.case_id} does not match its dataset content")
        return cls(
            receipt_id=stable_id(
                "eval-receipt",
                dataset.dataset_id,
                dataset.dataset_version,
                case.case_id,
                case.fingerprint,
            ),
            dataset_id=dataset.dataset_id,
            dataset_version=dataset.dataset_version,
            case_id=case.case_id,
            case_fingerprint=case.fingerprint,
            versions=case.versions,
        )


def load_dataset(path: Union[str, Path]) -> EvaluationDataset:
    """Load and validate a JSON dataset without accessing external services."""

    source_path = Path(path)
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
        return EvaluationDataset.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError, EvaluationContractError) as exc:
        if isinstance(exc, EvaluationContractError):
            raise
        raise EvaluationContractError(f"invalid evaluation dataset {source_path}: {exc}") from exc


def serialize_dataset(dataset: EvaluationDataset) -> str:
    """Serialize a validated dataset using deterministic JSON formatting."""

    return json.dumps(
        json.loads(canonical_json(dataset.model_dump(mode="json"))),
        ensure_ascii=False,
        indent=2,
    )


__all__ = [
    "EvalCase",
    "EvalEvidence",
    "EvalFact",
    "EvalScene",
    "EvalShotRules",
    "EvalSource",
    "EvalVersions",
    "EvaluationContractError",
    "EvaluationDataset",
    "EvaluationReceipt",
    "load_dataset",
    "serialize_dataset",
]
