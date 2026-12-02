from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.domain import ContractViolation, ErrorCode, RunStatus, WorkflowStepError
from agent_platform.providers import AnthropicModelAdapter, FakeModel
from agent_platform.runtime import WorkflowRuntime

SCRIPT = """SCENE 1: Room
角色：A；场景：Room；道具：Key。
A enters and waits.

SCENE 2: Hall
角色：B；场景：Hall；道具：Lamp。
B opens the door.
"""


def _runtime(tmp_path: Path, name: str, model: FakeModel) -> WorkflowRuntime:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / f'{name}.db'}",
        artifact_dir=tmp_path / f"{name}-artifacts",
    )
    return WorkflowRuntime(database=Database(settings), settings=settings, model=model)


def _unknown_run(tmp_path: Path, name: str = "unknown") -> tuple[WorkflowRuntime, str]:
    runtime = _runtime(tmp_path, name, FakeModel(mode="unknown"))
    result = runtime.create_legacy_run(project_id=f"{name}-project", script=SCRIPT)
    assert result.status == RunStatus.NEEDS_RECOVERY.value
    return runtime, result.run_id


def test_external_call_receipt_metadata_and_stale_callback_protection(tmp_path: Path) -> None:
    runtime, run_id = _unknown_run(tmp_path)
    call = runtime.repository.get_external_calls(run_id)[0]
    assert call.provider_request_id
    assert call.session_id
    assert call.nonce
    assert call.generation == 1
    assert call.correlation_id == runtime.repository.get_run(run_id).correlation_id

    with pytest.raises(ContractViolation, match="callback|receipt|nonce"):
        runtime.reconcile_external_call(
            call.id,
            outcome="abandoned",
            provider_request_id=call.provider_request_id,
            nonce="stale-nonce",
            generation=call.generation,
            actor="operator",
        )
    assert runtime.repository.get_external_calls(run_id)[0].status == "unknown"
    assert any(
        event.event_type == "external_call.stale_callback_rejected"
        for event in runtime.repository.get_events(run_id)
    )

    abandoned = runtime.reconcile_external_call(
        call.id,
        outcome="abandoned",
        provider_request_id=call.provider_request_id,
        nonce=call.nonce,
        generation=call.generation,
        actor="operator",
    )
    assert abandoned.status == RunStatus.FAILED.value
    assert runtime.repository.get_external_calls(run_id)[0].status == "abandoned"

    duplicate = runtime.reconcile_external_call(
        call.id,
        outcome="abandoned",
        provider_request_id=call.provider_request_id,
        nonce=call.nonce,
        generation=call.generation,
        actor="operator",
    )
    assert duplicate.status == RunStatus.FAILED.value
    with pytest.raises(ContractViolation, match="terminal|receipt|callback"):
        runtime.reconcile_external_call(
            call.id,
            outcome="succeeded",
            provider_request_id=call.provider_request_id,
            nonce=call.nonce,
            generation=call.generation,
            result=[],
            actor="late-provider",
        )


def test_successful_reconciliation_commits_result_once_and_resumes_run(tmp_path: Path) -> None:
    runtime, run_id = _unknown_run(tmp_path, "successful-reconcile")
    call = runtime.repository.get_external_calls(run_id)[0]
    context = runtime.repository.get_run(run_id).context_json
    facts = [
        {
            "fact_id": f"fact-{scene['scene_id']}",
            "kind": "action",
            "value": "action from source",
            "scene_id": scene["scene_id"],
            "evidence_ids": scene["evidence_ids"],
        }
        for scene in context["scenes"]
    ]

    runtime.model.mode = "success"
    resumed = runtime.reconcile_external_call(
        call.id,
        outcome="succeeded",
        provider_request_id=call.provider_request_id,
        nonce=call.nonce,
        generation=call.generation,
        result=facts,
        actor="provider-reconciler",
    )

    assert resumed.status == RunStatus.WAITING_REVIEW.value
    assert runtime.repository.get_external_calls(run_id)[0].status == "succeeded"
    extract_step = runtime.repository.get_step(run_id, "extract_facts")
    assert extract_step.status == "succeeded"
    assert len([call for call in runtime.model.calls if call["operation"] == "generate_facts"]) == 1
    assert (
        len([call for call in runtime.model.calls if call["operation"] == "generate_storyboard"])
        == 1
    )
    assert any(
        event.event_type == "external_call.reconciled"
        for event in runtime.repository.get_events(run_id)
    )

    duplicate = runtime.reconcile_external_call(
        call.id,
        outcome="succeeded",
        provider_request_id=call.provider_request_id,
        nonce=call.nonce,
        generation=call.generation,
        result=facts,
        actor="provider-reconciler",
    )
    assert duplicate.status == RunStatus.WAITING_REVIEW.value
    assert len(runtime.repository.get_attempts(run_id)) == 8


def test_anthropic_adapter_exposes_provider_receipt_and_marks_network_timeout_unknown() -> None:
    class Messages:
        def create(self, **kwargs: object) -> object:
            return SimpleNamespace(
                id="msg_o4_001",
                content=[SimpleNamespace(text="[]")],
            )

    adapter = AnthropicModelAdapter(
        api_key="offline-test-key",
        model="claude-test",
        client=SimpleNamespace(messages=Messages()),
    )
    adapter.generate_facts(script_text=SCRIPT, scenes=[])
    assert adapter.last_call_metadata is not None
    assert adapter.last_call_metadata.provider_request_id == "msg_o4_001"
    assert adapter.last_call_metadata.session_id
    assert adapter.last_call_metadata.nonce
    assert adapter.last_call_metadata.generation == 1

    class TimeoutMessages:
        def create(self, **kwargs: object) -> object:
            raise TimeoutError("provider read timeout")

    timeout_adapter = AnthropicModelAdapter(
        api_key="offline-test-key",
        model="claude-test",
        client=SimpleNamespace(messages=TimeoutMessages()),
    )
    with pytest.raises(WorkflowStepError) as error:
        timeout_adapter.generate_facts(script_text=SCRIPT, scenes=[])
    assert error.value.code == ErrorCode.TIMEOUT
    assert error.value.retriable is True
    assert timeout_adapter.last_call_metadata is not None


def test_o4_reconciliation_does_not_allow_unknown_retry_without_operator_decision(
    tmp_path: Path,
) -> None:
    runtime, run_id = _unknown_run(tmp_path, "retry-guard")
    call = runtime.repository.get_external_calls(run_id)[0]
    with pytest.raises(WorkflowStepError) as error:
        runtime.retry(run_id, step_name=call.operation)
    assert error.value.code == ErrorCode.EXTERNAL_RESULT_UNKNOWN


def test_provider_success_stays_reconciling_when_local_commit_fails(
    tmp_path: Path, monkeypatch
) -> None:
    runtime, run_id = _unknown_run(tmp_path, "commit-failure")
    call = runtime.repository.get_external_calls(run_id)[0]
    context = runtime.repository.get_run(run_id).context_json
    result = [
        {
            "fact_id": f"fact-{scene['scene_id']}",
            "kind": "action",
            "value": "action from source",
            "scene_id": scene["scene_id"],
            "evidence_ids": scene["evidence_ids"],
        }
        for scene in context["scenes"]
    ]

    def fail_commit(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated database commit failure")

    monkeypatch.setattr(runtime, "_commit_reconciled_external_result", fail_commit)
    with pytest.raises(WorkflowStepError) as error:
        runtime.reconcile_external_call(
            call.id,
            outcome="succeeded",
            provider_request_id=call.provider_request_id,
            nonce=call.nonce,
            generation=call.generation,
            result=result,
        )
    assert error.value.code == ErrorCode.PERSISTENCE_ERROR
    assert runtime.repository.get_external_calls(run_id)[0].status == "reconciling"
    assert runtime.repository.get_run(run_id).status == RunStatus.NEEDS_RECOVERY.value


def test_o4_reconciliation_is_exposed_through_versioned_api_and_cli(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    import agent_platform.api as api
    from agent_platform.cli import main as cli_main

    runtime, run_id = _unknown_run(tmp_path, "control-plane")
    monkeypatch.setattr(api, "runtime", runtime)
    client = TestClient(api.app)
    call = runtime.repository.get_external_calls(run_id)[0]
    assert client.get(f"/api/v1/external-calls/{call.id}").status_code == 200
    stale = runtime.create_legacy_run(project_id="stale-project", script=SCRIPT)
    stale_call = runtime.repository.get_external_calls(stale.run_id)[0]
    stale_response = client.post(
        f"/api/v1/external-calls/{stale_call.id}/reconcile",
        json={
            "outcome": "abandoned",
            "provider_request_id": stale_call.provider_request_id,
            "nonce": "stale",
            "generation": stale_call.generation,
        },
    )
    assert stale_response.status_code == 409
    assert stale_response.json()["detail"]["code"] == "contract_violation"
    assert stale_response.json()["detail"]["correlation_id"]
    response = client.post(
        f"/api/v1/external-calls/{call.id}/reconcile",
        json={
            "outcome": "abandoned",
            "provider_request_id": call.provider_request_id,
            "nonce": call.nonce,
            "generation": call.generation,
            "actor": "api-operator",
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == RunStatus.FAILED.value
    assert (
        "/api/v1/external-calls/{external_call_id}/reconcile"
        in client.get("/openapi.json").json()["paths"]
    )

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'cli.db'}")
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "cli-artifacts"))
    cli_runtime = _runtime(tmp_path, "cli", FakeModel(mode="unknown"))
    cli_result = cli_runtime.create_legacy_run(project_id="cli-project", script=SCRIPT)
    cli_call = cli_runtime.repository.get_external_calls(cli_result.run_id)[0]
    assert (
        cli_main(
            [
                "--json",
                "external-call",
                "reconcile",
                "--external-call-id",
                cli_call.id,
                "--outcome",
                "abandoned",
                "--provider-request-id",
                cli_call.provider_request_id,
                "--nonce",
                cli_call.nonce,
                "--generation",
                str(cli_call.generation),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == RunStatus.FAILED.value
