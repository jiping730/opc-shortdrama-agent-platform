from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_platform.evaluation.datasets import (
    EvaluationContractError,
    EvaluationDataset,
    EvaluationReceipt,
    load_dataset,
    serialize_dataset,
)

EXAMPLE_DATASET = Path("examples/evaluation/golden_cases.json")


def _payload() -> dict:
    return json.loads(EXAMPLE_DATASET.read_text(encoding="utf-8"))


def test_o7_l1_golden_dataset_is_a_valid_contract() -> None:
    dataset = load_dataset(EXAMPLE_DATASET)

    assert dataset.dataset_version == "1.0.0"
    assert len(dataset.cases) == 1
    case = dataset.cases[0]
    assert case.case_id == case.expected_case_id
    assert len(case.fingerprint) == 64
    assert {scene.scene_id for scene in case.expected_scenes} == {
        evidence.scene_id for evidence in case.expected_evidence
    }


@pytest.mark.parametrize("missing", ["dataset_id", "dataset_version", "cases"])
def test_o7_l1_requires_dataset_metadata(missing: str) -> None:
    payload = _payload()
    payload.pop(missing)

    with pytest.raises(ValidationError):
        EvaluationDataset.model_validate(payload)


def test_o7_l1_requires_case_source_and_version_metadata() -> None:
    payload = _payload()
    case = payload["cases"][0]
    case.pop("source")

    with pytest.raises(ValidationError):
        EvaluationDataset.model_validate(payload)

    payload = _payload()
    payload["cases"][0].pop("versions")
    with pytest.raises(ValidationError):
        EvaluationDataset.model_validate(payload)


def test_o7_l1_rejects_non_synthetic_or_redacted_sources() -> None:
    payload = _payload()
    payload["cases"][0]["source"]["source_type"] = "real_project"

    with pytest.raises(ValidationError):
        EvaluationDataset.model_validate(payload)


def test_o7_l1_fingerprint_is_deterministic_and_tracks_versions() -> None:
    first = load_dataset(EXAMPLE_DATASET).cases[0]
    second = load_dataset(EXAMPLE_DATASET).cases[0]
    assert first.fingerprint == second.fingerprint
    assert first.case_id == second.case_id

    changed = first.model_copy(deep=True)
    changed.versions.model_version = "fake-v2"
    assert changed.fingerprint != first.fingerprint


def test_o7_l1_forbids_unknown_fields() -> None:
    payload = _payload()
    payload["cases"][0]["unexpected"] = "must fail"

    with pytest.raises(ValidationError):
        EvaluationDataset.model_validate(payload)


@pytest.mark.parametrize("value", ["C:\\private\\script.txt", "/private/script.txt"])
def test_o7_l1_rejects_absolute_paths_in_public_metadata(value: str) -> None:
    payload = _payload()
    payload["cases"][0]["source"]["source_id"] = value

    with pytest.raises((ValidationError, EvaluationContractError)):
        EvaluationDataset.model_validate(payload)


def test_o7_l1_round_trip_and_receipt_are_serializable() -> None:
    dataset = load_dataset(EXAMPLE_DATASET)
    restored = EvaluationDataset.model_validate_json(serialize_dataset(dataset))
    assert restored.model_dump(mode="json") == dataset.model_dump(mode="json")

    receipt = EvaluationReceipt.from_case(dataset, dataset.cases[0])
    restored_receipt = EvaluationReceipt.model_validate_json(receipt.model_dump_json())
    assert restored_receipt == receipt
    assert restored_receipt.status == "contract_validated"


def test_o7_l1_rejects_secret_like_content() -> None:
    payload = _payload()
    payload["cases"][0]["script_text"] = "SCENE 1: Room\napi_key=sk-test-not-a-secret"

    with pytest.raises((ValidationError, EvaluationContractError)):
        EvaluationDataset.model_validate(payload)
