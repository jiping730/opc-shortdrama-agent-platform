from __future__ import annotations

import math
from time import perf_counter
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..domain import canonical_json, stable_id
from ..providers import ProviderUsageMetadata
from ..schemas import Fact, Scene, Shot
from .calibration import LatencyPercentiles, compute_latency_percentiles
from .datasets import (
    EvalCase,
    EvalEvidence,
    EvaluationContractError,
    EvaluationDataset,
    EvalVersions,
)
from .scorer import (
    EvaluationScore,
    RegressionReceipt,
    ScoreThresholds,
    build_regression_receipt,
    score_case,
)


class EvaluationCostPolicy(BaseModel):
    """Explicit token-price assumptions for offline cost estimates."""

    model_config = ConfigDict(extra="forbid")

    currency: str = Field(default="USD", min_length=1, max_length=12)
    input_cost_per_1k: float = Field(default=0.0, ge=0)
    output_cost_per_1k: float = Field(default=0.0, ge=0)
    cache_read_input_cost_per_1k: float = Field(default=0.0, ge=0)
    cache_creation_input_cost_per_1k: float = Field(default=0.0, ge=0)
    pricing_version: str = Field(default="unpriced.v1", min_length=1, max_length=120)
    pricing_source: str = Field(default="none", min_length=1, max_length=80)

    @property
    def cost_basis(self) -> str:
        return (
            "configured_estimate"
            if (
                self.input_cost_per_1k
                or self.output_cost_per_1k
                or self.cache_read_input_cost_per_1k
                or self.cache_creation_input_cost_per_1k
            )
            else "no_charge"
        )


class ModelCallMetric(BaseModel):
    """One instrumented provider call with estimated usage and latency."""

    model_config = ConfigDict(extra="forbid")

    metric_schema_version: str = "evaluation-model-call.v1"
    call_no: int = Field(ge=1)
    operation: str = Field(min_length=1)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cache_read_input_tokens: int = Field(default=0, ge=0)
    cache_creation_input_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(ge=0)
    token_source: str = Field(min_length=1)
    latency_ms: float = Field(ge=0)
    estimated_cost: float = Field(ge=0)
    pricing_version: str = Field(min_length=1)
    success: bool
    error_code: Optional[str] = None

    @model_validator(mode="after")
    def validate_totals(self) -> "ModelCallMetric":
        expected = (
            self.input_tokens
            + self.output_tokens
            + self.cache_read_input_tokens
            + self.cache_creation_input_tokens
        )
        if self.total_tokens != expected:
            raise ValueError("total_tokens must equal all reported token categories")
        return self


class InstrumentedModelProvider:
    """Provider decorator that records local usage without changing Runtime semantics.

    Token counts use a deterministic UTF-8 character estimate. They are not claims
    about a remote tokenizer; a real provider adapter can replace this decorator
    with provider-reported usage in a later stage.
    """

    token_source = "deterministic_char_estimate_v1"

    def __init__(self, delegate: Any, *, cost_policy: EvaluationCostPolicy | None = None) -> None:
        self.delegate = delegate
        self.cost_policy = cost_policy or EvaluationCostPolicy()
        self.metrics: list[ModelCallMetric] = []

    @property
    def name(self) -> str:
        return str(getattr(self.delegate, "name", type(self.delegate).__name__.lower()))

    @property
    def version(self) -> str:
        return str(getattr(self.delegate, "version", "unknown"))

    @property
    def session_id(self) -> str | None:
        return getattr(self.delegate, "session_id", None)

    @property
    def last_call_metadata(self) -> Any:
        return getattr(self.delegate, "last_call_metadata", None)

    def generate_facts(self, *, script_text: str, scenes: list[Scene]) -> list[Fact]:
        payload = {
            "script_text": script_text,
            "scenes": [scene.model_dump(mode="json") for scene in scenes],
        }
        return self._invoke(
            "generate_facts",
            payload,
            lambda: self.delegate.generate_facts(script_text=script_text, scenes=scenes),
        )

    def generate_storyboard(
        self, *, script_text: str, scenes: list[Scene], facts: list[Fact]
    ) -> list[Shot]:
        payload = {
            "script_text": script_text,
            "scenes": [scene.model_dump(mode="json") for scene in scenes],
            "facts": [fact.model_dump(mode="json") for fact in facts],
        }
        return self._invoke(
            "generate_storyboard",
            payload,
            lambda: self.delegate.generate_storyboard(
                script_text=script_text, scenes=scenes, facts=facts
            ),
        )

    def revise_storyboard(
        self,
        *,
        script_text: str,
        scenes: list[Scene],
        facts: list[Fact],
        rejected_scene_ids: list[str],
    ) -> list[Shot]:
        payload = {
            "script_text": script_text,
            "scenes": [scene.model_dump(mode="json") for scene in scenes],
            "facts": [fact.model_dump(mode="json") for fact in facts],
            "rejected_scene_ids": list(rejected_scene_ids),
        }
        return self._invoke(
            "revise_storyboard",
            payload,
            lambda: self.delegate.revise_storyboard(
                script_text=script_text,
                scenes=scenes,
                facts=facts,
                rejected_scene_ids=rejected_scene_ids,
            ),
        )

    def _invoke(self, operation: str, payload: Mapping[str, Any], call: Callable[[], Any]) -> Any:
        input_tokens = estimate_tokens(payload)
        started = perf_counter()
        try:
            result = call()
        except Exception as exc:
            self.metrics.append(
                self._metric(
                    operation=operation,
                    input_tokens=input_tokens,
                    output_tokens=0,
                    latency_ms=(perf_counter() - started) * 1000,
                    success=False,
                    error_code=_error_code(exc),
                )
            )
            raise
        usage = self._provider_usage()
        if usage is None:
            input_tokens = estimate_tokens(payload)
            output_tokens = estimate_tokens(result)
            cache_read_input_tokens = 0
            cache_creation_input_tokens = 0
            token_source = self.token_source
        else:
            input_tokens = usage.input_tokens
            output_tokens = usage.output_tokens
            cache_read_input_tokens = usage.cache_read_input_tokens
            cache_creation_input_tokens = usage.cache_creation_input_tokens
            token_source = usage.source
        self.metrics.append(
            self._metric(
                operation=operation,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_input_tokens=cache_read_input_tokens,
                cache_creation_input_tokens=cache_creation_input_tokens,
                token_source=token_source,
                latency_ms=(perf_counter() - started) * 1000,
                success=True,
            )
        )
        return result

    def _provider_usage(self) -> ProviderUsageMetadata | None:
        usage = getattr(self.last_call_metadata, "usage", None)
        return usage if isinstance(usage, ProviderUsageMetadata) else None

    def _metric(
        self,
        *,
        operation: str,
        input_tokens: int,
        output_tokens: int,
        cache_read_input_tokens: int = 0,
        cache_creation_input_tokens: int = 0,
        token_source: str | None = None,
        latency_ms: float,
        success: bool,
        error_code: str | None = None,
    ) -> ModelCallMetric:
        total_tokens = (
            input_tokens + output_tokens + cache_read_input_tokens + cache_creation_input_tokens
        )
        estimated_cost = (
            input_tokens * self.cost_policy.input_cost_per_1k / 1000
            + output_tokens * self.cost_policy.output_cost_per_1k / 1000
            + cache_read_input_tokens * self.cost_policy.cache_read_input_cost_per_1k / 1000
            + cache_creation_input_tokens * self.cost_policy.cache_creation_input_cost_per_1k / 1000
        )
        return ModelCallMetric(
            call_no=len(self.metrics) + 1,
            operation=operation,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_input_tokens=cache_read_input_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
            total_tokens=total_tokens,
            token_source=token_source or self.token_source,
            latency_ms=round(max(0.0, latency_ms), 6),
            estimated_cost=round(estimated_cost, 8),
            success=success,
            error_code=str(error_code) if error_code else None,
            pricing_version=self.cost_policy.pricing_version,
        )


class RuntimeEvaluationMetrics(BaseModel):
    """Run-level metrics collected from Runtime persistence and provider calls."""

    model_config = ConfigDict(extra="forbid")

    metrics_schema_version: str = "evaluation-runtime-metrics.v1"
    run_id: str
    run_status: str
    provider_name: str
    provider_version: str
    token_source: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cache_read_input_tokens: int = Field(default=0, ge=0)
    cache_creation_input_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(ge=0)
    model_call_count: int = Field(ge=0)
    failed_model_call_count: int = Field(ge=0)
    model_latency_ms: float = Field(ge=0)
    latency_percentiles: LatencyPercentiles = Field(default_factory=LatencyPercentiles)
    run_duration_ms: float = Field(ge=0)
    attempt_count: int = Field(ge=0)
    retry_count: int = Field(ge=0)
    failed_attempt_count: int = Field(ge=0)
    reviewed_scene_count: int = Field(ge=0)
    rejected_scene_count: int = Field(ge=0)
    manual_modification_rate: float = Field(ge=0, le=1)
    estimated_cost: float = Field(ge=0)
    currency: str
    cost_basis: str
    pricing_version: str
    pricing_source: str

    @model_validator(mode="after")
    def validate_totals(self) -> "RuntimeEvaluationMetrics":
        expected = (
            self.input_tokens
            + self.output_tokens
            + self.cache_read_input_tokens
            + self.cache_creation_input_tokens
        )
        if self.total_tokens != expected:
            raise ValueError("runtime total_tokens must equal all token categories")
        if self.rejected_scene_count > self.reviewed_scene_count:
            raise ValueError("rejected scenes cannot exceed reviewed scenes")
        return self


class RuntimeEvaluationReceipt(BaseModel):
    """Serializable O7-L3 receipt combining score, regression and runtime metrics."""

    model_config = ConfigDict(extra="forbid")

    receipt_schema_version: str = "evaluation-runtime-receipt.v1"
    receipt_id: str
    regression: RegressionReceipt
    metrics: RuntimeEvaluationMetrics


def estimate_tokens(value: Any) -> int:
    """Estimate tokens deterministically as four UTF-8 bytes per token."""

    encoded = canonical_json(_jsonable(value)).encode("utf-8")
    return max(1, math.ceil(len(encoded) / 4))


def _error_code(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    if code is not None and hasattr(code, "value"):
        code = code.value
    return str(code or type(exc).__name__.lower())


def evaluate_runtime_run(
    dataset: EvaluationDataset,
    case: EvalCase,
    runtime: Any,
    run_id: str,
    *,
    instrumentation: InstrumentedModelProvider | None = None,
    baseline: EvaluationScore | None = None,
    thresholds: ScoreThresholds | None = None,
) -> RuntimeEvaluationReceipt:
    """Adapt a persisted Runtime result into the offline Scorer contract."""

    run = runtime.repository.get_run(run_id)
    if run is None:
        raise EvaluationContractError(f"runtime run {run_id} does not exist")
    instrumentation = instrumentation or getattr(runtime, "model", None)
    if not isinstance(instrumentation, InstrumentedModelProvider):
        raise EvaluationContractError(
            "runtime evaluation requires InstrumentedModelProvider to collect usage metrics"
        )
    context = dict(run.context_json or {})
    candidate = _adapt_runtime_context(case, context)
    score_versions = _runtime_versions(
        case, runtime, instrumentation, runtime.repository.get_attempts(run_id)
    )
    score = score_case(case, candidate=candidate, versions=score_versions)
    regression = build_regression_receipt(
        dataset,
        case,
        score,
        baseline=baseline,
        thresholds=thresholds,
    )
    metrics = _build_runtime_metrics(runtime, run, instrumentation)
    receipt_id = stable_id("eval-runtime-receipt", regression.receipt_id, run_id)
    return RuntimeEvaluationReceipt(receipt_id=receipt_id, regression=regression, metrics=metrics)


def _runtime_versions(
    case: EvalCase,
    runtime: Any,
    instrumentation: InstrumentedModelProvider,
    attempts: Sequence[Any],
) -> EvalVersions:
    prompt_version = next(
        (attempt.prompt_version for attempt in attempts if attempt.prompt_version),
        case.versions.prompt_version,
    )
    workflow_version = getattr(getattr(runtime, "workflow_definition", None), "version", None)
    return case.versions.model_copy(
        update={
            "model_version": instrumentation.version,
            "prompt_version": prompt_version,
            "workflow_version": workflow_version or case.versions.workflow_version,
        }
    )


def _build_runtime_metrics(
    runtime: Any, run: Any, instrumentation: InstrumentedModelProvider
) -> RuntimeEvaluationMetrics:
    calls = list(instrumentation.metrics)
    attempts = runtime.repository.get_attempts(run.id)
    reviews = runtime.repository.get_reviews(run.id)
    reviewed_scene_ids = {
        review.scene_id for review in reviews if review.status in {"approved", "rejected"}
    }
    rejected_scene_ids = {review.scene_id for review in reviews if review.status == "rejected"}
    input_tokens = sum(item.input_tokens for item in calls)
    output_tokens = sum(item.output_tokens for item in calls)
    cache_read_input_tokens = sum(item.cache_read_input_tokens for item in calls)
    cache_creation_input_tokens = sum(item.cache_creation_input_tokens for item in calls)
    token_sources = {item.token_source for item in calls}
    token_source = next(iter(token_sources), instrumentation.token_source)
    if len(token_sources) > 1:
        token_source = "mixed"
    run_duration_ms = _duration_ms(run.created_at, run.updated_at)
    return RuntimeEvaluationMetrics(
        run_id=run.id,
        run_status=run.status,
        provider_name=instrumentation.name,
        provider_version=instrumentation.version,
        token_source=token_source,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_input_tokens=cache_read_input_tokens,
        cache_creation_input_tokens=cache_creation_input_tokens,
        total_tokens=(
            input_tokens + output_tokens + cache_read_input_tokens + cache_creation_input_tokens
        ),
        model_call_count=len(calls),
        failed_model_call_count=sum(not item.success for item in calls),
        model_latency_ms=round(sum(item.latency_ms for item in calls), 6),
        latency_percentiles=compute_latency_percentiles([item.latency_ms for item in calls]),
        run_duration_ms=run_duration_ms,
        attempt_count=len(attempts),
        retry_count=sum(max(0, int(attempt.attempt_no) - 1) for attempt in attempts),
        failed_attempt_count=sum(attempt.status in {"failed", "unknown"} for attempt in attempts),
        reviewed_scene_count=len(reviewed_scene_ids),
        rejected_scene_count=len(rejected_scene_ids),
        manual_modification_rate=(
            round(len(rejected_scene_ids) / len(reviewed_scene_ids), 6)
            if reviewed_scene_ids
            else 0.0
        ),
        estimated_cost=round(sum(item.estimated_cost for item in calls), 8),
        currency=instrumentation.cost_policy.currency,
        cost_basis=instrumentation.cost_policy.cost_basis,
        pricing_version=instrumentation.cost_policy.pricing_version,
        pricing_source=instrumentation.cost_policy.pricing_source,
    )


def _adapt_runtime_context(
    case: EvalCase, context: Mapping[str, Any]
) -> Dict[str, List[Dict[str, Any]]]:
    runtime_scenes = [dict(item) for item in context.get("scenes", [])]
    expected_scene_by_runtime_id: Dict[str, str] = {}
    for runtime_scene in runtime_scenes:
        match = _match_scene(case, runtime_scene)
        if match is not None and runtime_scene.get("scene_id"):
            expected_scene_by_runtime_id[str(runtime_scene["scene_id"])] = match.scene_id

    evidence_map: Dict[str, str] = {}
    for runtime_evidence in context.get("evidence", []):
        item = dict(runtime_evidence)
        expected_scene_id = expected_scene_by_runtime_id.get(str(item.get("scene_id")))
        match = _match_evidence(case.expected_evidence, item, expected_scene_id)
        if match is not None and item.get("evidence_id"):
            evidence_map[str(item["evidence_id"])] = match.evidence_id

    shots: List[Dict[str, Any]] = []
    for raw in context.get("shots", []):
        shot = dict(raw)
        shot["scene_id"] = expected_scene_by_runtime_id.get(
            str(shot.get("scene_id")), shot.get("scene_id")
        )
        shot["evidence_ids"] = [
            evidence_map.get(str(evidence_id), evidence_id)
            for evidence_id in shot.get("evidence_ids", [])
        ]
        shots.append(shot)

    facts: List[Dict[str, Any]] = []
    for raw in context.get("facts", []):
        fact = dict(raw)
        fact["scene_id"] = expected_scene_by_runtime_id.get(
            str(fact.get("scene_id")), fact.get("scene_id")
        )
        fact["evidence_ids"] = [
            evidence_map.get(str(evidence_id), evidence_id)
            for evidence_id in fact.get("evidence_ids", [])
        ]
        if not fact.get("scene_id"):
            scene_ids = {
                next(
                    (
                        evidence.scene_id
                        for evidence in case.expected_evidence
                        if evidence.evidence_id == evidence_id
                    ),
                    None,
                )
                for evidence_id in fact["evidence_ids"]
            }
            scene_ids.discard(None)
            if len(scene_ids) == 1:
                fact["scene_id"] = next(iter(scene_ids))
        facts.append(fact)
    return {"shots": shots, "facts": facts}


def _match_scene(case: EvalCase, runtime_scene: Mapping[str, Any]) -> Any:
    exact = [
        scene
        for scene in case.expected_scenes
        if scene.source_start == runtime_scene.get("source_start")
        and scene.source_end == runtime_scene.get("source_end")
        and scene.source_text == runtime_scene.get("source_text")
    ]
    return exact[0] if len(exact) == 1 else None


def _match_evidence(
    expected: Sequence[EvalEvidence], runtime_evidence: Mapping[str, Any], scene_id: str | None
) -> Any:
    exact = [
        item
        for item in expected
        if item.scene_id == scene_id
        and item.source_start == runtime_evidence.get("source_start")
        and item.source_end == runtime_evidence.get("source_end")
        and item.source_text == runtime_evidence.get("source_text")
    ]
    return exact[0] if len(exact) == 1 else None


def _duration_ms(start: Any, end: Any) -> float:
    if start is None or end is None:
        return 0.0
    return round(max(0.0, (end - start).total_seconds() * 1000), 6)


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


__all__ = [
    "EvaluationCostPolicy",
    "InstrumentedModelProvider",
    "ModelCallMetric",
    "RuntimeEvaluationMetrics",
    "RuntimeEvaluationReceipt",
    "estimate_tokens",
    "evaluate_runtime_run",
]
