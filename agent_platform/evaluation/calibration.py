from __future__ import annotations

from statistics import fmean
from typing import List, Sequence

from pydantic import BaseModel, ConfigDict, Field

from ..domain import stable_id


class LatencyPercentiles(BaseModel):
    """Deterministic latency distribution summary in milliseconds."""

    model_config = ConfigDict(extra="forbid")

    sample_count: int = Field(default=0, ge=0)
    minimum_ms: float = Field(default=0, ge=0)
    mean_ms: float = Field(default=0, ge=0)
    p50_ms: float = Field(default=0, ge=0)
    p95_ms: float = Field(default=0, ge=0)
    p99_ms: float = Field(default=0, ge=0)
    maximum_ms: float = Field(default=0, ge=0)


def compute_latency_percentiles(values: Sequence[float]) -> LatencyPercentiles:
    """Return linearly interpolated p50/p95/p99 values for a local sample."""

    ordered = sorted(max(0.0, float(value)) for value in values)
    if not ordered:
        return LatencyPercentiles()
    return LatencyPercentiles(
        sample_count=len(ordered),
        minimum_ms=round(ordered[0], 6),
        mean_ms=round(fmean(ordered), 6),
        p50_ms=round(_percentile(ordered, 0.50), 6),
        p95_ms=round(_percentile(ordered, 0.95), 6),
        p99_ms=round(_percentile(ordered, 0.99), 6),
        maximum_ms=round(ordered[-1], 6),
    )


def _percentile(ordered: List[float], probability: float) -> float:
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


class CostObservation(BaseModel):
    """One local estimate compared with a provider invoice or test fixture."""

    model_config = ConfigDict(extra="forbid")

    estimated_cost: float = Field(ge=0)
    billed_cost: float = Field(ge=0)


class CostCalibrationReport(BaseModel):
    """Calibration error between configured pricing and observed billing."""

    model_config = ConfigDict(extra="forbid")

    calibration_schema_version: str = "evaluation-cost-calibration.v1"
    calibration_id: str
    provider_name: str
    pricing_version: str
    currency: str
    observation_count: int = Field(ge=0)
    estimated_cost_total: float = Field(ge=0)
    billed_cost_total: float = Field(ge=0)
    cost_delta: float
    absolute_error: float = Field(ge=0)
    relative_error: float = Field(ge=0)
    calibration_multiplier: float = Field(ge=0)


def calibrate_cost(
    provider_name: str,
    pricing_version: str,
    currency: str,
    observations: Sequence[CostObservation],
) -> CostCalibrationReport:
    """Calculate a reproducible pricing calibration report from local observations."""

    estimated = round(sum(item.estimated_cost for item in observations), 8)
    billed = round(sum(item.billed_cost for item in observations), 8)
    delta = round(billed - estimated, 8)
    absolute_error = round(abs(delta), 8)
    relative_error = round(absolute_error / billed, 8) if billed else 0.0
    multiplier = round(billed / estimated, 8) if estimated else 0.0
    calibration_id = stable_id(
        "cost-calibration",
        provider_name,
        pricing_version,
        currency,
        estimated,
        billed,
        len(observations),
    )
    return CostCalibrationReport(
        calibration_id=calibration_id,
        provider_name=provider_name,
        pricing_version=pricing_version,
        currency=currency,
        observation_count=len(observations),
        estimated_cost_total=estimated,
        billed_cost_total=billed,
        cost_delta=delta,
        absolute_error=absolute_error,
        relative_error=relative_error,
        calibration_multiplier=multiplier,
    )


__all__ = [
    "CostCalibrationReport",
    "CostObservation",
    "LatencyPercentiles",
    "calibrate_cost",
    "compute_latency_percentiles",
]
