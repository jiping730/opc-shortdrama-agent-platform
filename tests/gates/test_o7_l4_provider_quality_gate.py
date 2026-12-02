from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_platform.domain import content_hash
from agent_platform.evaluation.baseline import QualityBaselineStore
from agent_platform.evaluation.calibration import (
    CostObservation,
    calibrate_cost,
    compute_latency_percentiles,
)
from agent_platform.evaluation.datasets import load_dataset
from agent_platform.evaluation.runtime import (
    EvaluationCostPolicy,
    InstrumentedModelProvider,
)
from agent_platform.evaluation.scorer import (
    EvaluationScore,
    ScoreThresholds,
    build_regression_receipt,
)
from agent_platform.providers import AnthropicModelAdapter, ProviderUsageMetadata
from agent_platform.schemas import Scene

EXAMPLE_DATASET = Path("examples/evaluation/golden_cases.json")


class _FakeMessages:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        return SimpleNamespace(
            id="msg-o7-l4",
            content=[
                SimpleNamespace(
                    text=json.dumps(
                        [
                            {
                                "fact_id": "fact-1",
                                "kind": "character",
                                "value": "Lina",
                                "evidence_ids": ["evidence-1"],
                            }
                        ]
                    )
                )
            ],
            usage=SimpleNamespace(
                input_tokens=100,
                output_tokens=40,
                cache_read_input_tokens=10,
                cache_creation_input_tokens=5,
            ),
        )


class _FakeClient:
    def __init__(self) -> None:
        self.messages = _FakeMessages()


def _score(dataset, quality: float, suffix: str) -> EvaluationScore:
    case = dataset.cases[0]
    return EvaluationScore(
        case_id=case.case_id,
        case_fingerprint=case.fingerprint,
        candidate_fingerprint=content_hash(suffix),
        versions=case.versions,
        structure_valid=True,
        total_shot_count=2,
        valid_shot_count=2,
        invalid_shot_count=0,
        total_fact_count=2,
        valid_fact_count=2,
        invalid_fact_count=0,
        evidence_coverage=quality,
        expected_evidence_recall=quality,
        scene_completeness=quality,
        fact_coverage=quality,
        quality_score=quality,
        scene_scores=[],
    )


def test_o7_l4_anthropic_usage_is_provider_reported_without_network() -> None:
    adapter = AnthropicModelAdapter(
        api_key="test-only-key",
        model="claude-test",
        client=_FakeClient(),
    )
    instrumented = InstrumentedModelProvider(
        adapter,
        cost_policy=EvaluationCostPolicy(
            input_cost_per_1k=1.0,
            output_cost_per_1k=2.0,
            cache_read_input_cost_per_1k=0.5,
            cache_creation_input_cost_per_1k=0.7,
            pricing_version="anthropic-fixture-2026-01",
            pricing_source="provider_documentation",
        ),
    )
    instrumented.generate_facts(
        script_text="SCENE 1: Room",
        scenes=[
            Scene(
                scene_id="scene-1",
                scene_no=1,
                title="Room",
                source_start=0,
                source_end=14,
                source_text="SCENE 1: Room",
                evidence_ids=["evidence-1"],
            )
        ],
    )

    metric = instrumented.metrics[0]
    assert isinstance(adapter.last_call_metadata.usage, ProviderUsageMetadata)
    assert metric.token_source == "provider_reported"
    assert (metric.input_tokens, metric.output_tokens) == (100, 40)
    assert (metric.cache_read_input_tokens, metric.cache_creation_input_tokens) == (10, 5)
    assert metric.total_tokens == 155
    assert metric.estimated_cost == pytest.approx(0.1885)
    assert instrumented.cost_policy.pricing_version == "anthropic-fixture-2026-01"


def test_o7_l4_missing_provider_usage_falls_back_to_explicit_estimate() -> None:
    class NoUsageClient:
        def __init__(self) -> None:
            self.messages = SimpleNamespace(
                create=lambda **kwargs: SimpleNamespace(
                    id="msg-no-usage",
                    content=[SimpleNamespace(text="[]")],
                )
            )

    adapter = AnthropicModelAdapter(
        api_key="test-only-key", model="claude-test", client=NoUsageClient()
    )
    instrumented = InstrumentedModelProvider(adapter)
    instrumented.generate_facts(script_text="SCENE 1: Room", scenes=[])
    assert instrumented.metrics[0].token_source == "deterministic_char_estimate_v1"


def test_o7_l4_cost_calibration_reports_bias_and_multiplier() -> None:
    report = calibrate_cost(
        "anthropic",
        "pricing-fixture-v1",
        "USD",
        [
            CostObservation(estimated_cost=1.0, billed_cost=1.1),
            CostObservation(estimated_cost=0.5, billed_cost=0.7),
        ],
    )

    assert report.observation_count == 2
    assert report.estimated_cost_total == pytest.approx(1.5)
    assert report.billed_cost_total == pytest.approx(1.8)
    assert report.cost_delta == pytest.approx(0.3)
    assert report.calibration_multiplier == pytest.approx(1.2)
    assert report.relative_error == pytest.approx(1 / 6)


def test_o7_l4_latency_percentiles_are_deterministic() -> None:
    summary = compute_latency_percentiles([10, 20, 30, 40])

    assert summary.sample_count == 4
    assert summary.p50_ms == pytest.approx(25)
    assert summary.p95_ms == pytest.approx(38.5)
    assert summary.p99_ms == pytest.approx(39.7)


def test_o7_l4_quality_baseline_is_persisted_deduplicated_and_comparable(tmp_path: Path) -> None:
    dataset = load_dataset(EXAMPLE_DATASET)
    case = dataset.cases[0]
    store = QualityBaselineStore(tmp_path / "quality-baselines.json")
    first = build_regression_receipt(dataset, case, _score(dataset, 1.0, "first"))
    relaxed = ScoreThresholds(
        minimum_quality_score=0.0,
        minimum_evidence_coverage=0.0,
        minimum_expected_evidence_recall=0.0,
        minimum_scene_completeness=0.0,
        minimum_fact_coverage=0.0,
    )
    second = build_regression_receipt(
        dataset, case, _score(dataset, 0.9, "second"), thresholds=relaxed
    )

    baseline = store.record(first)
    baseline = store.record(second)
    duplicate = store.record(second)
    comparison = store.compare(_score(dataset, 0.8, "current"), max_quality_regression=0.05)

    assert baseline.summary.sample_count == 2
    assert duplicate.summary.sample_count == 2
    assert baseline.summary.quality_score_mean == pytest.approx(0.95)
    assert comparison.baseline_quality_score == pytest.approx(0.95)
    assert comparison.quality_delta == pytest.approx(-0.15)
    assert comparison.status == "failed"
    assert comparison.passed is False
    assert store.load().baselines[0].summary.sample_count == 2
