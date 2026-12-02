from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from ..domain import stable_id
from .datasets import EvaluationContractError
from .scorer import EvaluationScore, RegressionReceipt


class BaselineObservation(BaseModel):
    """Immutable quality observation retained by the local baseline ledger."""

    model_config = ConfigDict(extra="forbid")

    observation_schema_version: str = "evaluation-baseline-observation.v1"
    observation_id: str
    receipt_id: str
    dataset_id: str
    dataset_version: str
    case_id: str
    case_fingerprint: str
    quality_score: float = Field(ge=0, le=1)
    evidence_coverage: float = Field(ge=0, le=1)
    scene_completeness: float = Field(ge=0, le=1)
    fact_coverage: float = Field(ge=0, le=1)
    model_version: str
    prompt_version: str

    @classmethod
    def from_receipt(cls, receipt: RegressionReceipt) -> "BaselineObservation":
        score = receipt.score
        return cls(
            observation_id=stable_id("baseline-observation", receipt.receipt_id),
            receipt_id=receipt.receipt_id,
            dataset_id=receipt.dataset_id,
            dataset_version=receipt.dataset_version,
            case_id=receipt.case_id,
            case_fingerprint=receipt.case_fingerprint,
            quality_score=score.quality_score,
            evidence_coverage=score.evidence_coverage,
            scene_completeness=score.scene_completeness,
            fact_coverage=score.fact_coverage,
            model_version=score.versions.model_version,
            prompt_version=score.versions.prompt_version,
        )


class BaselineSummary(BaseModel):
    """Aggregates used to compare a new score with historical quality."""

    model_config = ConfigDict(extra="forbid")

    sample_count: int = Field(ge=0)
    quality_score_mean: float = Field(ge=0, le=1)
    quality_score_min: float = Field(ge=0, le=1)
    quality_score_max: float = Field(ge=0, le=1)
    quality_score_p50: float = Field(ge=0, le=1)
    quality_score_p95: float = Field(ge=0, le=1)
    evidence_coverage_mean: float = Field(ge=0, le=1)
    scene_completeness_mean: float = Field(ge=0, le=1)
    fact_coverage_mean: float = Field(ge=0, le=1)
    model_versions: List[str] = Field(default_factory=list)
    prompt_versions: List[str] = Field(default_factory=list)
    latest_receipt_id: Optional[str] = None


class QualityBaseline(BaseModel):
    """Long-term baseline for one dataset and immutable Golden Case."""

    model_config = ConfigDict(extra="forbid")

    baseline_schema_version: str = "evaluation-quality-baseline.v1"
    baseline_id: str
    dataset_id: str
    dataset_version: str
    case_id: str
    case_fingerprint: str
    observations: List[BaselineObservation] = Field(default_factory=list)
    summary: BaselineSummary


class BaselineLedger(BaseModel):
    """File-backed collection of baselines for multiple cases."""

    model_config = ConfigDict(extra="forbid")

    ledger_schema_version: str = "evaluation-baseline-ledger.v1"
    baselines: List[QualityBaseline] = Field(default_factory=list)


class BaselineComparison(BaseModel):
    """Decision comparing a current score with the historical baseline mean."""

    model_config = ConfigDict(extra="forbid")

    comparison_schema_version: str = "evaluation-baseline-comparison.v1"
    baseline_id: str
    case_id: str
    sample_count: int = Field(ge=1)
    current_quality_score: float = Field(ge=0, le=1)
    baseline_quality_score: float = Field(ge=0, le=1)
    quality_delta: float
    max_quality_regression: float = Field(ge=0, le=1)
    status: str
    passed: bool


class QualityBaselineStore:
    """Small local JSON ledger; no database or remote service is required."""

    def __init__(self, path: Union[str, Path]) -> None:
        self.path = Path(path)

    def load(self) -> BaselineLedger:
        if not self.path.exists():
            return BaselineLedger()
        try:
            return BaselineLedger.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise EvaluationContractError(
                f"invalid quality baseline ledger {self.path}: {exc}"
            ) from exc

    def get(
        self, dataset_id: str, case_id: str, *, dataset_version: str | None = None
    ) -> QualityBaseline | None:
        for baseline in self.load().baselines:
            if (
                baseline.dataset_id == dataset_id
                and baseline.case_id == case_id
                and (dataset_version is None or baseline.dataset_version == dataset_version)
            ):
                return baseline
        return None

    def record(self, receipt: RegressionReceipt, *, allow_failed: bool = False) -> QualityBaseline:
        if not receipt.passed and not allow_failed:
            raise EvaluationContractError(
                "failed regression receipts are not baseline observations"
            )
        ledger = self.load()
        observation = BaselineObservation.from_receipt(receipt)
        baseline = next(
            (
                item
                for item in ledger.baselines
                if item.dataset_id == receipt.dataset_id
                and item.dataset_version == receipt.dataset_version
                and item.case_id == receipt.case_id
                and item.case_fingerprint == receipt.case_fingerprint
            ),
            None,
        )
        if baseline is not None:
            if observation.receipt_id in {item.receipt_id for item in baseline.observations}:
                return baseline
            observations = [*baseline.observations, observation]
        else:
            observations = [observation]
        updated = _build_baseline(receipt, observations)
        if baseline is None:
            ledger.baselines.append(updated)
        else:
            ledger.baselines = [
                updated if item.baseline_id == baseline.baseline_id else item
                for item in ledger.baselines
            ]
        self._save(ledger)
        return updated

    def compare(
        self,
        score: EvaluationScore,
        *,
        max_quality_regression: float = 0.05,
    ) -> BaselineComparison:
        baseline = next(
            (
                item
                for item in self.load().baselines
                if item.case_id == score.case_id and item.case_fingerprint == score.case_fingerprint
            ),
            None,
        )
        if baseline is None:
            raise EvaluationContractError(f"no baseline exists for case {score.case_id}")
        return compare_with_baseline(score, baseline, max_quality_regression=max_quality_regression)

    def _save(self, ledger: BaselineLedger) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(f"{self.path.suffix}.tmp")
        temporary.write_text(ledger.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(self.path)


def compare_with_baseline(
    score: EvaluationScore,
    baseline: QualityBaseline,
    *,
    max_quality_regression: float = 0.05,
) -> BaselineComparison:
    if score.case_id != baseline.case_id or score.case_fingerprint != baseline.case_fingerprint:
        raise EvaluationContractError("score does not belong to the quality baseline")
    if not 0 <= max_quality_regression <= 1:
        raise EvaluationContractError("max_quality_regression must be between 0 and 1")
    baseline_quality = baseline.summary.quality_score_mean
    delta = round(score.quality_score - baseline_quality, 6)
    passed = delta >= -max_quality_regression
    return BaselineComparison(
        baseline_id=baseline.baseline_id,
        case_id=score.case_id,
        sample_count=baseline.summary.sample_count,
        current_quality_score=score.quality_score,
        baseline_quality_score=baseline_quality,
        quality_delta=delta,
        max_quality_regression=max_quality_regression,
        status="passed" if passed else "failed",
        passed=passed,
    )


def _build_baseline(
    receipt: RegressionReceipt, observations: List[BaselineObservation]
) -> QualityBaseline:
    summary = _summarize(observations)
    baseline_id = stable_id(
        "quality-baseline",
        receipt.dataset_id,
        receipt.dataset_version,
        receipt.case_id,
        receipt.case_fingerprint,
    )
    return QualityBaseline(
        baseline_id=baseline_id,
        dataset_id=receipt.dataset_id,
        dataset_version=receipt.dataset_version,
        case_id=receipt.case_id,
        case_fingerprint=receipt.case_fingerprint,
        observations=observations,
        summary=summary,
    )


def _summarize(observations: List[BaselineObservation]) -> BaselineSummary:
    quality = [item.quality_score for item in observations]
    return BaselineSummary(
        sample_count=len(observations),
        quality_score_mean=round(sum(quality) / len(quality), 6),
        quality_score_min=min(quality),
        quality_score_max=max(quality),
        quality_score_p50=round(_percentile(sorted(quality), 0.50), 6),
        quality_score_p95=round(_percentile(sorted(quality), 0.95), 6),
        evidence_coverage_mean=round(
            sum(item.evidence_coverage for item in observations) / len(observations), 6
        ),
        scene_completeness_mean=round(
            sum(item.scene_completeness for item in observations) / len(observations), 6
        ),
        fact_coverage_mean=round(
            sum(item.fact_coverage for item in observations) / len(observations), 6
        ),
        model_versions=sorted({item.model_version for item in observations}),
        prompt_versions=sorted({item.prompt_version for item in observations}),
        latest_receipt_id=observations[-1].receipt_id,
    )


def _percentile(ordered: List[float], probability: float) -> float:
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


__all__ = [
    "BaselineComparison",
    "BaselineLedger",
    "BaselineObservation",
    "BaselineSummary",
    "QualityBaseline",
    "QualityBaselineStore",
    "compare_with_baseline",
]
