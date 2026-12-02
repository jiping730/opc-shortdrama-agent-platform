"""Offline evaluation contracts and versioned golden datasets."""

from .datasets import (
    EvalCase,
    EvalEvidence,
    EvalFact,
    EvalScene,
    EvalShotRules,
    EvalSource,
    EvaluationContractError,
    EvaluationDataset,
    EvaluationReceipt,
    EvalVersions,
    load_dataset,
    serialize_dataset,
)
from .scorer import (
    EvaluationScore,
    EvaluationScoreIssue,
    RegressionReceipt,
    SceneScore,
    ScoreThresholds,
    build_regression_receipt,
    score_case,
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
    "EvaluationScore",
    "EvaluationScoreIssue",
    "RegressionReceipt",
    "SceneScore",
    "ScoreThresholds",
    "build_regression_receipt",
    "score_case",
]
