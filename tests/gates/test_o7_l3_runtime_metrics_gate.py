from __future__ import annotations

from pathlib import Path

import pytest

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.evaluation.datasets import load_dataset
from agent_platform.evaluation.runtime import (
    EvaluationCostPolicy,
    InstrumentedModelProvider,
    RuntimeEvaluationReceipt,
    evaluate_runtime_run,
)
from agent_platform.providers import FakeModel
from agent_platform.runtime import WorkflowRuntime

EXAMPLE_DATASET = Path("examples/evaluation/fake_runtime_case.json")
SCRIPT = (
    "SCENE 1: Studio\n角色：Lina；场景：Studio；道具：Ticket。\n\n"
    "SCENE 2: Street\n角色：Mina；场景：Street；道具：Umbrella。\n"
)


def _runtime(tmp_path: Path) -> tuple[WorkflowRuntime, InstrumentedModelProvider]:
    instrumented = InstrumentedModelProvider(
        FakeModel(),
        cost_policy=EvaluationCostPolicy(
            input_cost_per_1k=0.01,
            output_cost_per_1k=0.02,
        ),
    )
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'o7-l3.db'}",
        artifact_dir=tmp_path / "artifacts",
    )
    return WorkflowRuntime(
        database=Database(settings), settings=settings, model=instrumented
    ), instrumented


def _run_with_one_rejected_scene(runtime: WorkflowRuntime) -> str:
    created = runtime.create_legacy_run(project_id="o7-l3-project", script=SCRIPT)
    reviews = runtime.repository.get_reviews(created.run_id)
    assert len(reviews) == 2
    runtime.reject_review(reviews[0].id, "local-reviewer", "revise this scene")
    runtime.approve_review(reviews[1].id, "local-reviewer")
    runtime.retry(created.run_id, scene_ids=[reviews[0].scene_id])
    pending = runtime.repository.get_reviews(created.run_id, status="pending")
    assert len(pending) == 1
    runtime.approve_review(pending[0].id, "local-reviewer", "approved after revision")
    assert runtime.repository.get_run(created.run_id).status == "completed"
    return created.run_id


def test_o7_l3_connects_fake_model_runtime_and_collects_offline_metrics(tmp_path: Path) -> None:
    dataset = load_dataset(EXAMPLE_DATASET)
    case = dataset.cases[0]
    runtime, instrumented = _runtime(tmp_path)
    run_id = _run_with_one_rejected_scene(runtime)

    receipt = evaluate_runtime_run(dataset, case, runtime, run_id, instrumentation=instrumented)

    assert receipt.regression.passed is True
    assert receipt.regression.score.quality_score == pytest.approx(1.0)
    assert receipt.metrics.provider_name == "fake"
    assert receipt.metrics.provider_version == "fake-v1"
    assert receipt.metrics.model_call_count == 3
    assert receipt.metrics.failed_model_call_count == 0
    assert receipt.metrics.input_tokens > 0
    assert receipt.metrics.output_tokens > 0
    assert receipt.metrics.total_tokens == (
        receipt.metrics.input_tokens + receipt.metrics.output_tokens
    )
    assert receipt.metrics.model_latency_ms >= 0
    assert receipt.metrics.run_duration_ms >= 0
    assert receipt.metrics.attempt_count > 0
    assert receipt.metrics.retry_count == 1
    assert receipt.metrics.reviewed_scene_count == 2
    assert receipt.metrics.rejected_scene_count == 1
    assert receipt.metrics.manual_modification_rate == pytest.approx(0.5)
    assert receipt.metrics.estimated_cost > 0
    assert receipt.metrics.cost_basis == "configured_estimate"
    assert receipt.metrics.token_source == "deterministic_char_estimate_v1"

    restored = RuntimeEvaluationReceipt.model_validate_json(receipt.model_dump_json())
    assert restored == receipt


def test_o7_l3_token_and_cost_accounting_is_deterministic_for_same_payload() -> None:
    first = InstrumentedModelProvider(
        FakeModel(), cost_policy=EvaluationCostPolicy(input_cost_per_1k=1, output_cost_per_1k=2)
    )
    second = InstrumentedModelProvider(
        FakeModel(), cost_policy=EvaluationCostPolicy(input_cost_per_1k=1, output_cost_per_1k=2)
    )
    # A provider call is deliberately made through the same public adapter contract.
    first.generate_facts(script_text="SCENE 1: Room", scenes=[])
    second.generate_facts(script_text="SCENE 1: Room", scenes=[])

    assert first.metrics[0].input_tokens == second.metrics[0].input_tokens
    assert first.metrics[0].output_tokens == second.metrics[0].output_tokens
    assert first.metrics[0].estimated_cost == second.metrics[0].estimated_cost


def test_o7_l3_failed_provider_call_is_counted_without_becoming_success(tmp_path: Path) -> None:
    instrumented = InstrumentedModelProvider(FakeModel(mode="model_error"))
    with pytest.raises(Exception):
        instrumented.generate_facts(script_text="SCENE 1: Room", scenes=[])

    assert instrumented.metrics[0].success is False
    assert instrumented.metrics[0].output_tokens == 0
    assert instrumented.metrics[0].error_code == "model_error"
