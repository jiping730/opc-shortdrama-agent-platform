"""Opt-in PostgreSQL evidence for worker takeover and outbox operations."""

from __future__ import annotations

import json
import multiprocessing
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.outbox import OutboxDelivery, OutboxPublisher
from agent_platform.queue import DatabaseTaskQueue, QueueLeaseError
from agent_platform.repository import Repository


def _time(second: int = 0) -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=second)


def _database_url() -> str:
    value = os.getenv("POSTGRES_TEST_DATABASE_URL")
    if not value:
        pytest.skip("POSTGRES_TEST_DATABASE_URL is not configured")
    return value


def _lease_then_exit(database_url: str, result_path: str) -> None:
    settings = Settings(
        database_url=database_url, artifact_dir=Path(result_path).parent / "child-artifacts"
    )
    queue = DatabaseTaskQueue(Database(settings))
    message = queue.lease(worker_id="postgres-worker-a", visibility_timeout=5, now=_time())
    if message is None:
        raise RuntimeError("worker-a did not receive a task")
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
    # Exit without ack: this is the worker crash boundary.


def _repository(database_url: str, tmp_path: Path) -> Repository:
    database = Database(Settings(database_url=database_url, artifact_dir=tmp_path / "artifacts"))
    database.create_all()
    suffix = uuid4().hex[:12]
    repository = Repository(database)
    repository.ensure_project(f"pg-o5-project-{suffix}", f"pg-o5-workspace-{suffix}")
    repository.ensure_defaults(
        ["prepare_input"],
        workflow_name=f"pg-o5-worker-{suffix}",
        workflow_version="pg-o5-v1",
        workflow_description="PostgreSQL worker and outbox evidence",
    )
    workflow_version = repository.list_workflows()[0][1]
    repository.create_run(
        run_id=f"pg-o5-run-{suffix}",
        project_id=f"pg-o5-project-{suffix}",
        workflow_version_id=workflow_version.id,
        input_artifact_id=None,
        input_hash=f"pg-o5-input-{suffix}",
        correlation_id=f"pg-o5-correlation-{suffix}",
        context={},
        step_names=["prepare_input"],
    )
    return repository


@pytest.mark.integration
def test_postgres_worker_process_restart_reclaims_expired_lease(tmp_path: Path) -> None:
    database_url = _database_url()
    repository = _repository(database_url, tmp_path)
    run_id = repository.list_runs()[0].id
    queue = DatabaseTaskQueue(repository.db)
    message = queue.enqueue("run.execute", {"run_id": run_id})
    result_path = tmp_path / "postgres-worker-a.json"

    context = multiprocessing.get_context("spawn")
    process = context.Process(target=_lease_then_exit, args=(database_url, str(result_path)))
    process.start()
    process.join(timeout=30)
    assert process.exitcode == 0

    stale = json.loads(result_path.read_text(encoding="utf-8"))
    assert queue.recover_expired(now=_time(6)) == [message.message_id]
    replacement = queue.lease(worker_id="postgres-worker-b", visibility_timeout=5, now=_time(6))
    assert replacement is not None
    assert replacement.fencing_token == stale["fencing_token"] + 1

    with pytest.raises(QueueLeaseError):
        queue.ack(
            message.message_id,
            lease_owner=stale["lease_owner"],
            fencing_token=stale["fencing_token"],
            now=_time(6),
        )
    queue.ack(
        replacement.message_id,
        lease_owner="postgres-worker-b",
        fencing_token=replacement.fencing_token,
        now=_time(6),
    )


class _PostgresIdempotentSink:
    def __init__(self) -> None:
        self.keys: set[str] = set()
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
        if idempotency_key in self.keys:
            return OutboxDelivery(deduplicated=True)
        self.keys.add(idempotency_key)
        if self.raise_after_accept:
            self.raise_after_accept = False
            raise KeyboardInterrupt("publisher stopped after sink acceptance")
        return OutboxDelivery()


@pytest.mark.integration
def test_postgres_outbox_restart_is_idempotent(tmp_path: Path) -> None:
    database_url = _database_url()
    repository = _repository(database_url, tmp_path)
    run_id = repository.list_runs()[0].id
    repository.create_event(run_id, "run.completed", {"run_id": run_id})
    sink = _PostgresIdempotentSink()
    sink.raise_after_accept = True

    with pytest.raises(KeyboardInterrupt):
        OutboxPublisher(repository, sink).publish_once()
    assert len(repository.get_outbox_events(status="pending")) == 1

    report = OutboxPublisher(repository, sink).publish_once()
    assert report.deduplicated == 1
    assert report.pending_after == 0
    assert len(repository.get_outbox_events(status="published")) == 1
