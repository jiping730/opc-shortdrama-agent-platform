from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_platform.evaluation.datasets import load_dataset
from agent_platform.evaluation.scorer import (
    EvaluationContractError,
    EvaluationScore,
    EvaluationScoreIssue,
    RegressionReceipt,
    ScoreThresholds,
    build_regression_receipt,
    score_case,
)

EXAMPLE_DATASET = Path("examples/evaluation/golden_cases.json")


def _dataset():
    return load_dataset(EXAMPLE_DATASET)


def _candidate() -> dict:
    return {
        "facts": [
            {
                "fact_id": "candidate-studio-prop",
                "scene_id": "eval-scene_5596838b0b7efc63",
                "kind": "prop",
                "value": "Lina holds a ticket",
                "evidence_ids": ["eval-evidence-studio"],
            },
            {
                "fact_id": "candidate-street-action",
                "scene_id": "eval-scene_81cd8e63076549ac",
                "kind": "action",
                "value": "Lina walks in rain",
                "evidence_ids": ["eval-evidence-street"],
            },
        ],
        "shots": [
            {
                "scene_id": "eval-scene_5596838b0b7efc63",
                "shot_id": "candidate-shot-1",
                "shot_type": "medium",
                "duration_hint": "3s",
                "location": "Studio",
                "characters": ["Lina"],
                "action": "Lina holds a ticket",
                "camera": "static medium shot",
                "dialogue_or_voiceover": "",
                "visual_intent": "Establish the ticket and Lina's resolve",
                "evidence_ids": ["eval-evidence-studio"],
            },
            {
                "scene_id": "eval-scene_81cd8e63076549ac",
                "shot_id": "candidate-shot-2",
                "shot_type": "wide",
                "duration_hint": "3s",
                "location": "Street",
                "characters": ["Lina"],
                "action": "Lina walks in rain",
                "camera": "wide tracking shot",
                "dialogue_or_voiceover": "",
                "visual_intent": "Show Lina moving through the rain",
                "evidence_ids": ["eval-evidence-street"],
            },
        ],
    }


def test_o7_l2_perfect_candidate_has_full_coverage_and_completeness() -> None:
    dataset = _dataset()
    score = score_case(dataset.cases[0], candidate=_candidate())

    assert score.structure_valid is True
    assert score.evidence_coverage == pytest.approx(1.0)
    assert score.expected_evidence_recall == pytest.approx(1.0)
    assert score.scene_completeness == pytest.approx(1.0)
    assert score.fact_coverage == pytest.approx(1.0)
    assert score.quality_score == pytest.approx(1.0)
    assert score.issues == []
    assert score.valid_shot_count == 2
    assert score.valid_fact_count == 2


def test_o7_l2_unknown_evidence_is_not_counted_and_scene_is_incomplete() -> None:
    candidate = _candidate()
    candidate["shots"][0]["evidence_ids"] = ["unknown-evidence"]
    candidate["shots"].pop()
    score = score_case(_dataset().cases[0], candidate=candidate)

    assert score.structure_valid is False
    assert score.evidence_coverage == pytest.approx(0.0)
    assert score.expected_evidence_recall == pytest.approx(0.0)
    assert score.scene_completeness == pytest.approx(0.0)
    assert score.fact_coverage == pytest.approx(1.0)
    assert score.missing_scene_ids == ["eval-scene_5596838b0b7efc63", "eval-scene_81cd8e63076549ac"]
    assert any(issue.code == "shot_evidence_unknown" for issue in score.issues)


def test_o7_l2_schema_and_rule_errors_are_returned_as_structured_issues() -> None:
    candidate = _candidate()
    candidate["shots"][0].pop("camera")
    candidate["shots"][1]["shot_type"] = "extreme"
    unknown_scene_shot = candidate["shots"][1].copy()
    unknown_scene_shot["scene_id"] = "missing-scene"
    unknown_scene_shot["shot_id"] = "bad"
    candidate["shots"].append(unknown_scene_shot)
    score = score_case(_dataset().cases[0], candidate=candidate)

    assert score.invalid_shot_count == 3
    codes = {issue.code for issue in score.issues}
    assert {"shot_schema_invalid", "shot_type_not_allowed", "shot_scene_unknown"} <= codes
    assert all(isinstance(issue, EvaluationScoreIssue) for issue in score.issues)


def test_o7_l2_candidate_fingerprint_is_stable_and_changes_with_output() -> None:
    case = _dataset().cases[0]
    first = score_case(case, candidate=_candidate())
    second = score_case(case, candidate=_candidate())
    assert first.candidate_fingerprint == second.candidate_fingerprint

    changed = _candidate()
    changed["shots"][0]["visual_intent"] = "A changed intent"
    assert score_case(case, candidate=changed).candidate_fingerprint != first.candidate_fingerprint


def test_o7_l2_requires_matching_dataset_version() -> None:
    versions = _dataset().cases[0].versions.model_copy(update={"dataset_version": "2.0.0"})

    with pytest.raises(EvaluationContractError, match="dataset_version"):
        score_case(_dataset().cases[0], candidate=_candidate(), versions=versions)


def test_o7_l2_regression_receipt_has_deterministic_pass_fail_decision() -> None:
    dataset = _dataset()
    case = dataset.cases[0]
    baseline_score = score_case(case, candidate=_candidate())
    baseline = build_regression_receipt(dataset, case, baseline_score)
    assert baseline.passed is True
    assert baseline.regression_status == "baseline_not_available"

    degraded = _candidate()
    degraded["shots"].pop()
    current_score = score_case(case, candidate=degraded)
    current = build_regression_receipt(
        dataset,
        case,
        current_score,
        baseline=baseline.score,
        thresholds=ScoreThresholds(max_quality_regression=0.05),
    )

    assert current.passed is False
    assert current.regression_status == "failed"
    assert current.quality_delta == pytest.approx(-0.15)
    assert any("quality score" in reason for reason in current.reasons)
    repeated = build_regression_receipt(
        dataset,
        case,
        current_score,
        baseline=baseline.score,
        thresholds=ScoreThresholds(max_quality_regression=0.05),
    )
    assert repeated.receipt_id == current.receipt_id
    restored = RegressionReceipt.model_validate_json(current.model_dump_json())
    assert restored == current


def test_o7_l2_receipt_rejects_score_from_another_case() -> None:
    dataset = _dataset()
    case = dataset.cases[0]
    score = score_case(case, candidate=_candidate())
    forged = score.model_copy(update={"case_id": "other-case"})

    with pytest.raises(EvaluationContractError, match="case"):
        build_regression_receipt(dataset, case, forged)


def test_o7_l2_score_contract_forbids_unknown_fields() -> None:
    score = score_case(_dataset().cases[0], candidate=_candidate())
    payload = score.model_dump(mode="json")
    payload["unknown"] = True

    with pytest.raises(ValidationError):
        EvaluationScore.model_validate(payload)
