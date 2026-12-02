from __future__ import annotations

from typing import Any, List, Literal, Mapping, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..domain import content_hash, stable_id
from ..schemas import Fact, Shot
from .datasets import (
    EvalCase,
    EvaluationContractError,
    EvaluationDataset,
    EvalVersions,
)


class EvaluationScoreIssue(BaseModel):
    """A deterministic, machine-readable scoring finding."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=500)
    severity: Literal["error", "warning"] = "error"
    scene_id: Optional[str] = None
    item_id: Optional[str] = None


class SceneScore(BaseModel):
    """Per-scene completeness details used by the aggregate score."""

    model_config = ConfigDict(extra="forbid")

    scene_id: str
    expected_shots: int = Field(ge=1)
    valid_shots: int = Field(ge=0)
    complete: bool


class EvaluationScore(BaseModel):
    """Offline quality result for one candidate against one golden case."""

    model_config = ConfigDict(extra="forbid")

    score_schema_version: str = "evaluation-score.v1"
    case_id: str
    case_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    candidate_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    versions: EvalVersions
    structure_valid: bool
    total_shot_count: int = Field(ge=0)
    valid_shot_count: int = Field(ge=0)
    invalid_shot_count: int = Field(ge=0)
    total_fact_count: int = Field(ge=0)
    valid_fact_count: int = Field(ge=0)
    invalid_fact_count: int = Field(ge=0)
    evidence_coverage: float = Field(ge=0, le=1)
    expected_evidence_recall: float = Field(ge=0, le=1)
    scene_completeness: float = Field(ge=0, le=1)
    fact_coverage: float = Field(ge=0, le=1)
    quality_score: float = Field(ge=0, le=1)
    scene_scores: List[SceneScore]
    complete_scene_ids: List[str] = Field(default_factory=list)
    missing_scene_ids: List[str] = Field(default_factory=list)
    underfilled_scene_ids: List[str] = Field(default_factory=list)
    issues: List[EvaluationScoreIssue] = Field(default_factory=list)


class ScoreThresholds(BaseModel):
    """Explicit acceptance thresholds for a local regression decision."""

    model_config = ConfigDict(extra="forbid")

    minimum_quality_score: float = Field(default=0.8, ge=0, le=1)
    minimum_evidence_coverage: float = Field(default=1.0, ge=0, le=1)
    minimum_expected_evidence_recall: float = Field(default=1.0, ge=0, le=1)
    minimum_scene_completeness: float = Field(default=1.0, ge=0, le=1)
    minimum_fact_coverage: float = Field(default=1.0, ge=0, le=1)
    max_invalid_shots: int = Field(default=0, ge=0)
    max_invalid_facts: int = Field(default=0, ge=0)
    max_quality_regression: float = Field(default=0.05, ge=0, le=1)


class RegressionReceipt(BaseModel):
    """Serializable decision record for an offline evaluation regression."""

    model_config = ConfigDict(extra="forbid")

    receipt_schema_version: str = "evaluation-regression-receipt.v1"
    receipt_id: str
    dataset_id: str
    dataset_version: str
    case_id: str
    case_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    candidate_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    score: EvaluationScore
    baseline_candidate_fingerprint: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    baseline_quality_score: Optional[float] = Field(default=None, ge=0, le=1)
    quality_delta: Optional[float] = Field(default=None, ge=-1, le=1)
    thresholds: ScoreThresholds
    regression_status: Literal["baseline_not_available", "passed", "failed"]
    passed: bool
    reasons: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_identity(self) -> "RegressionReceipt":
        if self.score.case_id != self.case_id:
            raise ValueError("receipt case_id must match score case_id")
        if self.score.case_fingerprint != self.case_fingerprint:
            raise ValueError("receipt case_fingerprint must match score case_fingerprint")
        if self.score.candidate_fingerprint != self.candidate_fingerprint:
            raise ValueError("receipt candidate_fingerprint must match score candidate_fingerprint")
        if self.baseline_candidate_fingerprint is None:
            if self.baseline_quality_score is not None or self.quality_delta is not None:
                raise ValueError("baseline values require a baseline candidate fingerprint")
            if self.regression_status != "baseline_not_available":
                raise ValueError("missing baseline must use baseline_not_available status")
        elif self.baseline_quality_score is None or self.quality_delta is None:
            raise ValueError("baseline fingerprint requires baseline score and quality delta")
        return self


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _as_items(value: Any, *, name: str) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise EvaluationContractError(f"candidate {name} must be a JSON array")
    return list(value)


def _candidate_parts(candidate: Any, facts: Optional[Sequence[Any]]) -> Tuple[List[Any], List[Any]]:
    if isinstance(candidate, BaseModel):
        payload = candidate.model_dump(mode="json")
        if not isinstance(payload, Mapping):
            raise EvaluationContractError("candidate model must serialize to an object")
        raw_shots = payload.get("shots")
        raw_facts = facts if facts is not None else payload.get("facts", [])
    elif isinstance(candidate, Mapping):
        raw_shots = candidate.get("shots")
        raw_facts = facts if facts is not None else candidate.get("facts", [])
    else:
        raw_shots = candidate
        raw_facts = facts or []
    if raw_shots is None:
        raise EvaluationContractError("candidate must contain a shots array")
    return _as_items(raw_shots, name="shots"), _as_items(raw_facts, name="facts")


def _item_id(item: Any, key: str) -> Optional[str]:
    if isinstance(item, Mapping):
        value = item.get(key)
        return str(value) if value is not None else None
    return None


def _normalized_text(value: str) -> str:
    return " ".join(value.split()).casefold()


def _issue(
    code: str,
    message: str,
    *,
    scene_id: Optional[str] = None,
    item_id: Optional[str] = None,
    severity: Literal["error", "warning"] = "error",
) -> EvaluationScoreIssue:
    return EvaluationScoreIssue(
        code=code,
        message=message,
        scene_id=scene_id,
        item_id=item_id,
        severity=severity,
    )


def score_case(
    case: EvalCase,
    *,
    candidate: Any,
    facts: Optional[Sequence[Any]] = None,
    versions: Optional[EvalVersions] = None,
) -> EvaluationScore:
    """Score a candidate storyboard and optional facts against one golden case.

    The scorer is deterministic and offline. ``candidate`` can be a list of shots,
    a ``{"shots": [...], "facts": [...]}`` mapping, or a Pydantic model exposing
    ``shots``. Invalid items become structured findings instead of exceptions so a
    regression report remains available for failed model output.
    """

    score_versions = versions or case.versions
    if score_versions.dataset_version != case.versions.dataset_version:
        raise EvaluationContractError(
            "candidate versions.dataset_version must match the golden case dataset_version"
        )
    raw_shots, raw_facts = _candidate_parts(candidate, facts)
    candidate_fingerprint = _candidate_fingerprint(raw_shots, raw_facts)
    expected_scenes = {scene.scene_id: scene for scene in case.expected_scenes}
    expected_evidence = {item.evidence_id: item for item in case.expected_evidence}
    expected_facts = {
        (fact.scene_id, fact.kind, _normalized_text(fact.value)): fact
        for fact in case.expected_facts
    }
    issues: List[EvaluationScoreIssue] = []
    valid_shots: List[Shot] = []
    seen_shot_ids: set[str] = set()
    cited_evidence_ids: set[str] = set()

    for raw_shot in raw_shots:
        item_id = _item_id(raw_shot, "shot_id")
        try:
            shot = Shot.model_validate(raw_shot)
        except ValidationError:
            issues.append(
                _issue(
                    "shot_schema_invalid",
                    "candidate shot does not satisfy the Shot schema",
                    item_id=item_id,
                )
            )
            continue

        shot_valid = True
        if shot.shot_id in seen_shot_ids:
            issues.append(
                _issue(
                    "shot_id_duplicate",
                    "candidate shot_id is duplicated",
                    scene_id=shot.scene_id,
                    item_id=shot.shot_id,
                )
            )
            shot_valid = False
        seen_shot_ids.add(shot.shot_id)
        if shot.scene_id not in expected_scenes:
            issues.append(
                _issue(
                    "shot_scene_unknown",
                    "candidate shot references an unknown golden scene",
                    scene_id=shot.scene_id,
                    item_id=shot.shot_id,
                )
            )
            shot_valid = False
        if (
            case.shot_rules.allowed_shot_types
            and shot.shot_type not in case.shot_rules.allowed_shot_types
        ):
            issues.append(
                _issue(
                    "shot_type_not_allowed",
                    "candidate shot_type is not allowed by the golden rules",
                    scene_id=shot.scene_id,
                    item_id=shot.shot_id,
                )
            )
            shot_valid = False

        unknown_evidence = [
            evidence_id for evidence_id in shot.evidence_ids if evidence_id not in expected_evidence
        ]
        if unknown_evidence:
            issues.append(
                _issue(
                    "shot_evidence_unknown",
                    "candidate shot references unknown evidence",
                    scene_id=shot.scene_id,
                    item_id=shot.shot_id,
                )
            )
            shot_valid = False
        cross_scene_evidence = [
            evidence_id
            for evidence_id in shot.evidence_ids
            if evidence_id in expected_evidence
            and expected_evidence[evidence_id].scene_id != shot.scene_id
        ]
        if cross_scene_evidence:
            issues.append(
                _issue(
                    "shot_evidence_cross_scene",
                    "candidate shot evidence must belong to the shot scene",
                    scene_id=shot.scene_id,
                    item_id=shot.shot_id,
                )
            )
            shot_valid = False
        if shot_valid:
            valid_shots.append(shot)
            cited_evidence_ids.update(shot.evidence_ids)

    valid_facts: List[Fact] = []
    seen_fact_ids: set[str] = set()
    matched_fact_keys: set[Tuple[str, str, str]] = set()
    for raw_fact in raw_facts:
        item_id = _item_id(raw_fact, "fact_id")
        try:
            fact = Fact.model_validate(raw_fact)
        except ValidationError:
            issues.append(
                _issue(
                    "fact_schema_invalid",
                    "candidate fact does not satisfy the Fact schema",
                    item_id=item_id,
                )
            )
            continue
        fact_valid = True
        if fact.fact_id in seen_fact_ids:
            issues.append(
                _issue(
                    "fact_id_duplicate",
                    "candidate fact_id is duplicated",
                    scene_id=fact.scene_id,
                    item_id=fact.fact_id,
                )
            )
            fact_valid = False
        seen_fact_ids.add(fact.fact_id)
        if fact.scene_id not in expected_scenes:
            issues.append(
                _issue(
                    "fact_scene_unknown",
                    "candidate fact references an unknown golden scene",
                    scene_id=fact.scene_id,
                    item_id=fact.fact_id,
                )
            )
            fact_valid = False
        if any(evidence_id not in expected_evidence for evidence_id in fact.evidence_ids):
            issues.append(
                _issue(
                    "fact_evidence_unknown",
                    "candidate fact references unknown evidence",
                    scene_id=fact.scene_id,
                    item_id=fact.fact_id,
                )
            )
            fact_valid = False
        if any(
            evidence_id in expected_evidence
            and expected_evidence[evidence_id].scene_id != fact.scene_id
            for evidence_id in fact.evidence_ids
        ):
            issues.append(
                _issue(
                    "fact_evidence_cross_scene",
                    "candidate fact evidence must belong to the fact scene",
                    scene_id=fact.scene_id,
                    item_id=fact.fact_id,
                )
            )
            fact_valid = False
        if fact_valid:
            valid_facts.append(fact)
            key = (fact.scene_id or "", fact.kind, _normalized_text(fact.value))
            expected = expected_facts.get(key)
            if expected is not None and set(fact.evidence_ids) == set(expected.evidence_ids):
                matched_fact_keys.add(key)
            elif expected is None:
                issues.append(
                    _issue(
                        "fact_not_in_golden",
                        "candidate fact is structurally valid but absent from the golden facts",
                        severity="warning",
                        scene_id=fact.scene_id,
                        item_id=fact.fact_id,
                    )
                )

    total_shots = len(raw_shots)
    valid_shot_count = len(valid_shots)
    total_facts = len(raw_facts)
    valid_fact_count = len(valid_facts)
    evidence_coverage = valid_shot_count / total_shots if total_shots else 0.0
    expected_evidence_recall = (
        len(cited_evidence_ids) / len(expected_evidence) if expected_evidence else 1.0
    )

    scene_scores: List[SceneScore] = []
    complete_scene_ids: List[str] = []
    missing_scene_ids: List[str] = []
    underfilled_scene_ids: List[str] = []
    valid_shots_by_scene = {scene_id: 0 for scene_id in expected_scenes}
    for shot in valid_shots:
        valid_shots_by_scene[shot.scene_id] += 1
    for scene in case.expected_scenes:
        valid_count = valid_shots_by_scene[scene.scene_id]
        complete = valid_count >= case.shot_rules.minimum_shots_per_scene
        scene_scores.append(
            SceneScore(
                scene_id=scene.scene_id,
                expected_shots=case.shot_rules.minimum_shots_per_scene,
                valid_shots=valid_count,
                complete=complete,
            )
        )
        if complete:
            complete_scene_ids.append(scene.scene_id)
        elif valid_count == 0:
            missing_scene_ids.append(scene.scene_id)
        else:
            underfilled_scene_ids.append(scene.scene_id)

    scene_completeness = len(complete_scene_ids) / len(expected_scenes) if expected_scenes else 1.0
    fact_coverage = len(matched_fact_keys) / len(expected_facts) if expected_facts else 1.0
    structure_valid = (
        bool(raw_shots) and len(valid_shots) == total_shots and (len(valid_facts) == total_facts)
    )
    structural_component = 1.0 if structure_valid else 0.0
    quality_score = round(
        0.2 * structural_component
        + 0.3 * evidence_coverage
        + 0.3 * scene_completeness
        + 0.2 * fact_coverage,
        6,
    )
    return EvaluationScore(
        case_id=case.case_id,
        case_fingerprint=case.fingerprint,
        candidate_fingerprint=candidate_fingerprint,
        versions=score_versions,
        structure_valid=structure_valid,
        total_shot_count=total_shots,
        valid_shot_count=valid_shot_count,
        invalid_shot_count=total_shots - valid_shot_count,
        total_fact_count=total_facts,
        valid_fact_count=valid_fact_count,
        invalid_fact_count=total_facts - valid_fact_count,
        evidence_coverage=round(evidence_coverage, 6),
        expected_evidence_recall=round(expected_evidence_recall, 6),
        scene_completeness=round(scene_completeness, 6),
        fact_coverage=round(fact_coverage, 6),
        quality_score=quality_score,
        scene_scores=scene_scores,
        complete_scene_ids=complete_scene_ids,
        missing_scene_ids=missing_scene_ids,
        underfilled_scene_ids=underfilled_scene_ids,
        issues=issues,
    )


def _candidate_fingerprint(raw_shots: Sequence[Any], raw_facts: Sequence[Any]) -> str:
    return content_hash({"shots": _jsonable(list(raw_shots)), "facts": _jsonable(list(raw_facts))})


def build_regression_receipt(
    dataset: EvaluationDataset,
    case: EvalCase,
    score: EvaluationScore,
    *,
    baseline: Optional[EvaluationScore] = None,
    thresholds: Optional[ScoreThresholds] = None,
) -> RegressionReceipt:
    """Create a deterministic pass/fail receipt for a scored candidate."""

    dataset_case = next((item for item in dataset.cases if item.case_id == case.case_id), None)
    if dataset_case is None or dataset_case.fingerprint != case.fingerprint:
        raise EvaluationContractError("case is not the exact case stored in the dataset")
    if score.case_id != case.case_id or score.case_fingerprint != case.fingerprint:
        raise EvaluationContractError("score does not belong to the supplied case")
    if score.versions.dataset_version != dataset.dataset_version:
        raise EvaluationContractError("score dataset_version does not match the dataset")
    if baseline is not None:
        if baseline.case_id != case.case_id or baseline.case_fingerprint != case.fingerprint:
            raise EvaluationContractError("baseline score does not belong to the supplied case")
        if baseline.versions.dataset_version != dataset.dataset_version:
            raise EvaluationContractError("baseline dataset_version does not match the dataset")

    active_thresholds = thresholds or ScoreThresholds()
    reasons: List[str] = []
    if score.invalid_shot_count > active_thresholds.max_invalid_shots:
        reasons.append(
            f"invalid shots {score.invalid_shot_count} exceed "
            f"maximum {active_thresholds.max_invalid_shots}"
        )
    if score.invalid_fact_count > active_thresholds.max_invalid_facts:
        reasons.append(
            f"invalid facts {score.invalid_fact_count} exceed "
            f"maximum {active_thresholds.max_invalid_facts}"
        )
    if score.quality_score < active_thresholds.minimum_quality_score:
        reasons.append(
            f"quality score {score.quality_score:.6f} is below "
            f"minimum {active_thresholds.minimum_quality_score:.6f}"
        )
    if score.evidence_coverage < active_thresholds.minimum_evidence_coverage:
        reasons.append(
            f"evidence coverage {score.evidence_coverage:.6f} is below "
            f"minimum {active_thresholds.minimum_evidence_coverage:.6f}"
        )
    if score.expected_evidence_recall < active_thresholds.minimum_expected_evidence_recall:
        reasons.append(
            f"expected evidence recall {score.expected_evidence_recall:.6f} is below "
            f"minimum {active_thresholds.minimum_expected_evidence_recall:.6f}"
        )
    if score.scene_completeness < active_thresholds.minimum_scene_completeness:
        reasons.append(
            f"scene completeness {score.scene_completeness:.6f} is below "
            f"minimum {active_thresholds.minimum_scene_completeness:.6f}"
        )
    if score.fact_coverage < active_thresholds.minimum_fact_coverage:
        reasons.append(
            f"fact coverage {score.fact_coverage:.6f} is below "
            f"minimum {active_thresholds.minimum_fact_coverage:.6f}"
        )

    baseline_candidate_fingerprint = None
    baseline_quality_score = None
    quality_delta = None
    if baseline is None:
        regression_status = "baseline_not_available"
    else:
        baseline_candidate_fingerprint = baseline.candidate_fingerprint
        baseline_quality_score = baseline.quality_score
        quality_delta = round(score.quality_score - baseline.quality_score, 6)
        if quality_delta < -active_thresholds.max_quality_regression:
            reasons.append(
                f"quality score delta {quality_delta:.6f} exceeds allowed regression "
                f"-{active_thresholds.max_quality_regression:.6f}"
            )
        regression_status = "failed" if reasons else "passed"

    passed = not reasons
    receipt_id = _receipt_id(
        dataset,
        case,
        score,
        baseline_candidate_fingerprint,
        active_thresholds,
    )
    return RegressionReceipt(
        receipt_id=receipt_id,
        dataset_id=dataset.dataset_id,
        dataset_version=dataset.dataset_version,
        case_id=case.case_id,
        case_fingerprint=case.fingerprint,
        candidate_fingerprint=score.candidate_fingerprint,
        score=score,
        baseline_candidate_fingerprint=baseline_candidate_fingerprint,
        baseline_quality_score=baseline_quality_score,
        quality_delta=quality_delta,
        thresholds=active_thresholds,
        regression_status=regression_status,
        passed=passed,
        reasons=reasons,
    )


def _receipt_id(
    dataset: EvaluationDataset,
    case: EvalCase,
    score: EvaluationScore,
    baseline_candidate_fingerprint: Optional[str],
    thresholds: ScoreThresholds,
) -> str:
    return stable_id(
        "eval-regression-receipt",
        dataset.dataset_id,
        dataset.dataset_version,
        case.case_id,
        case.fingerprint,
        score.candidate_fingerprint,
        baseline_candidate_fingerprint or "no-baseline",
        thresholds.model_dump_json(),
    )


__all__ = [
    "EvaluationContractError",
    "EvaluationScore",
    "EvaluationScoreIssue",
    "RegressionReceipt",
    "SceneScore",
    "ScoreThresholds",
    "build_regression_receipt",
    "score_case",
]
