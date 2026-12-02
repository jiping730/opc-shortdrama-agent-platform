from __future__ import annotations

import json
import multiprocessing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.outbox import OutboxDelivery, OutboxPublisher
from agent_platform.queue import QueueLeaseError, SQLiteTaskQueue
from agent_platform.repository import Repository


def _time(second: int = 0) -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=second)


def _lease_then_exit(queue_path: str, result_path: str) -> None:
    queue = SQLiteTaskQueue(Path(queue_path))
    message = queue.lease(worker_id="worker-a", visibility_timeout=5, now=_time())
    assert message is not None
    Path(result_path).write_text(
        json.dumps(
            {
                "message_id": message.message_id,
                "lease_owner": message.lease_owner,
                "fencing_token": message.fencing_token,
            }
        ),
        encoding="utf-8",
    )
    # The process exits before ack, representing a hard worker stop.


def test_worker_process_restart_reclaims_expired_lease(tmp_path: Path) -> None:
    queue_path = tmp_path / "worker-restart.db"
    result_path = tmp_path / "worker-a.json"
    queue = SQLiteTaskQueue(queue_path)
    message = queue.enqueue("run.execute", {"run_id": "run-worker-restart"})

    context = multiprocessing.get_context("spawn")
    process = context.Process(target=_lease_then_exit, args=(str(queue_path), str(result_path)))
    process.start()
    process.join(timeout=20)
    assert process.exitcode == 0

    stale = json.loads(result_path.read_text(encoding="utf-8"))
    recovered = queue.recover_expired(now=_time(6))
    assert recovered == [message.message_id]
    replacement = queue.lease(worker_id="worker-b", visibility_timeout=5, now=_time(6))
    assert replacement is not None
    assert replacement.fencing_token == stale["fencing_token"] + 1

    with pytest.raises(QueueLeaseError):
        queue.ack(
            message.message_id,
            lease_owner=stale["lease_owner"],
            fencing_token=stale["fencing_token"],
            now=_time(6),
        )

    acknowledged = queue.ack(
        replacement.message_id,
        lease_owner="worker-b",
        fencing_token=replacement.fencing_token,
        now=_time(6),
    )
    assert acknowledged.status == "succeeded"


class _IdempotentSink:
    def __init__(self) -> None:
        self.calls = 0
        self.keys: set[str] = set()
        self.fail = False
        self.raise_after_accept = False

    def publish(
        self,
        *,
        idempotency_key: str,
        event_type: str,
        aggregate_id: str,
        payload: dict[str, Any],
        correlation_id: str | None,
    ) -> OutboxDelivery:
        del event_type, aggregate_id, payload, correlation_id
        self.calls += 1
        if self.fail:
            raise RuntimeError("sink unavailable")
        if idempotency_key in self.keys:
            return OutboxDelivery(deduplicated=True)
        self.keys.add(idempotency_key)
        if self.raise_after_accept:
            self.raise_after_accept = False
            raise KeyboardInterrupt("publisher stopped after sink acceptance")
        return OutboxDelivery()


def _repository(tmp_path: Path) -> Repository:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'outbox-ops.db'}",
        artifact_dir=tmp_path / "artifacts",
    )
    database = Database(settings)
    database.create_all()
    repository = Repository(database)
    repository.ensure_project("project-outbox-ops", "workspace-outbox-ops")
    repository.ensure_defaults(
        ["prepare_input"],
        workflow_name="outbox-ops",
        workflow_version="outbox-ops-v1",
        workflow_description="O5 outbox operations gate",
    )
    workflow_version = repository.list_workflows()[0][1]
    repository.create_run(
        run_id="run-outbox-ops",
        project_id="project-outbox-ops",
        workflow_version_id=workflow_version.id,
        input_artifact_id=None,
        input_hash="outbox-ops-input",
        correlation_id="outbox-ops-correlation",
        context={},
        step_names=["prepare_input"],
    )
    return repository


def test_outbox_restart_deduplicates_after_sink_acceptance(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    event = repository.create_event("run-outbox-ops", "run.completed", {"run_id": "run-outbox-ops"})
    sink = _IdempotentSink()
    sink.raise_after_accept = True

    first = OutboxPublisher(repository, sink).publish_once
    with pytest.raises(KeyboardInterrupt):
        first()
    assert repository.get_outbox_events(status="pending")

    second = OutboxPublisher(repository, sink).publish_once()
    assert second.deduplicated == 1
    assert second.delivered == 0
    assert second.failed == 0
    assert second.pending_after == 0
    assert sink.calls == 2
    assert repository.get_outbox_events(status="pending") == []
    assert repository.get_outbox_events(status="published")[0].event_id == event.id


def test_outbox_sink_failure_keeps_event_pending_for_retry(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    repository.create_event("run-outbox-ops", "run.failed", {"error_code": "tool_error"})
    sink = _IdempotentSink()
    sink.fail = True

    report = OutboxPublisher(repository, sink).publish_once()
    assert report.selected == 1
    assert report.failed == 1
    assert report.pending_after == 1
    assert report.failures[0].error_code == "outbox_publish_failed"
