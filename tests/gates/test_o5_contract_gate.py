from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_platform.artifact_storage import (
    ArtifactStorageError,
    LocalArtifactStore,
    S3ArtifactStore,
)
from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.observability import (
    AlertManager,
    AlertRule,
    InMemoryAlertSink,
    PrometheusMetricsBackend,
    RuntimeMetrics,
    RuntimeTracer,
)
from agent_platform.providers import FakeModel
from agent_platform.queue import DatabaseTaskQueue, QueueLeaseError, SQLiteTaskQueue
from agent_platform.repository import Repository
from agent_platform.runtime import WorkflowRuntime


def _time(second: int = 0) -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=second)


def test_sqlite_queue_lease_heartbeat_expiry_and_fencing(tmp_path: Path) -> None:
    queue = SQLiteTaskQueue(tmp_path / "queue.db", max_attempts=3)
    message = queue.enqueue("run.execute", {"run_id": "run-1"}, idempotency_key="run-1")

    first = queue.lease(worker_id="worker-a", visibility_timeout=5, now=_time())
    assert first is not None
    assert first.message_id == message.message_id
    assert first.lease_owner == "worker-a"
    assert first.fencing_token == 1

    renewed = queue.heartbeat(
        first.message_id,
        lease_owner="worker-a",
        fencing_token=first.fencing_token,
        visibility_timeout=5,
        now=_time(3),
    )
    assert renewed.lease_until == _time(8)

    assert queue.recover_expired(now=_time(9)) == [message.message_id]
    second = queue.lease(worker_id="worker-b", visibility_timeout=5, now=_time(9))
    assert second is not None
    assert second.fencing_token == 2

    with pytest.raises(QueueLeaseError, match="fencing|owner"):
        queue.ack(
            first.message_id,
            lease_owner="worker-a",
            fencing_token=first.fencing_token,
            now=_time(9),
        )

    acknowledged = queue.ack(
        second.message_id,
        lease_owner="worker-b",
        fencing_token=second.fencing_token,
        now=_time(9),
    )
    assert acknowledged.status == "succeeded"


def test_sqlite_queue_backoff_and_dead_letter(tmp_path: Path) -> None:
    queue = SQLiteTaskQueue(tmp_path / "queue.db", max_attempts=2)
    message = queue.enqueue("run.execute", {"run_id": "run-2"})

    first = queue.lease(worker_id="worker-a", visibility_timeout=10, now=_time())
    assert first is not None
    retrying = queue.nack(
        first.message_id,
        "transient failure",
        requeue=True,
        lease_owner="worker-a",
        fencing_token=first.fencing_token,
        retry_delay=10,
        now=_time(1),
    )
    assert retrying.status == "queued"
    assert retrying.retry_at == _time(11)
    assert queue.lease(worker_id="worker-b", visibility_timeout=10, now=_time(2)) is None

    second = queue.lease(worker_id="worker-b", visibility_timeout=10, now=_time(11))
    assert second is not None
    dead = queue.nack(
        second.message_id,
        "second failure",
        requeue=True,
        lease_owner="worker-b",
        fencing_token=second.fencing_token,
        now=_time(12),
    )
    assert dead.status == "failed"
    assert dead.dead_letter is True
    assert queue.get(message.message_id).dead_letter is True


def test_run_event_and_outbox_event_are_persisted_together(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'outbox.db'}",
        artifact_dir=tmp_path / "artifacts",
    )
    database = Database(settings)
    database.create_all()
    repository = Repository(database)
    repository.ensure_project("project-o5", "workspace-o5")

    repository.ensure_defaults(
        ["prepare_input"],
        workflow_name="test-workflow",
        workflow_version="test-v1",
        workflow_description="O5 test workflow",
    )
    repository.create_run(
        run_id="run-o5",
        project_id="project-o5",
        workflow_version_id=repository.list_workflows()[0][1].id,
        input_artifact_id=None,
        input_hash="input-o5",
        correlation_id="corr-o5",
        context={},
        step_names=["prepare_input"],
    )
    event = repository.create_event("run-o5", "o5.test", {"value": "same transaction"})
    outbox = repository.get_outbox_events()

    matching = [item for item in outbox if item.event_id == event.id]
    assert len(matching) == 1
    assert matching[0].status == "pending"
    assert matching[0].payload_json == {"value": "same transaction"}


def test_metrics_capture_worker_safe_observability_shape() -> None:
    metrics = RuntimeMetrics()
    with metrics.step("run.execute"):
        pass
    snapshot = metrics.snapshot()
    assert snapshot["counters"]["steps.started"] == 1
    assert snapshot["counters"]["steps.succeeded"] == 1
    assert snapshot["durations_ms"]["run.execute"]["count"] == 1


def test_prometheus_backend_exports_runtime_metrics() -> None:
    backend = PrometheusMetricsBackend()
    metrics = RuntimeMetrics(backend=backend)
    with metrics.step("run.execute"):
        pass
    metrics.increment("external_calls.unknown")
    exposition = backend.render()
    assert "agent_workflow_steps_started_total 1" in exposition
    assert "agent_workflow_steps_succeeded_total 1" in exposition
    assert "agent_workflow_external_calls_unknown_total 1" in exposition


def test_alert_manager_emits_threshold_alert_once() -> None:
    sink = InMemoryAlertSink()
    alerts = AlertManager(
        [AlertRule("unknown-results", "external_calls.unknown", 1, severity="critical")],
        sink=sink,
    )
    metrics = RuntimeMetrics(alert_manager=alerts)
    metrics.increment("external_calls.unknown")
    first = metrics.snapshot()
    second = metrics.snapshot()
    assert first["alerts"][0]["name"] == "unknown-results"
    assert second["alerts"] == first["alerts"]
    assert len(sink.alerts) == 1


def test_runtime_tracer_uses_injected_opentelemetry_boundary() -> None:
    class FakeSpan:
        def __init__(self) -> None:
            self.attributes: dict[str, object] = {}

        def set_attribute(self, key: str, value: object) -> None:
            self.attributes[key] = value

    class FakeTracer:
        def __init__(self) -> None:
            self.spans: list[FakeSpan] = []

        class _SpanContext:
            def __init__(self, owner: "FakeTracer", span: FakeSpan) -> None:
                self.owner = owner
                self.span = span

            def __enter__(self) -> FakeSpan:
                self.owner.spans.append(self.span)
                return self.span

            def __exit__(self, *_: object) -> None:
                return None

        def start_as_current_span(self, _: str, **__: object) -> "FakeTracer._SpanContext":
            return self._SpanContext(self, FakeSpan())

    tracer = FakeTracer()
    runtime_tracer = RuntimeTracer(tracer)
    with runtime_tracer.span("workflow.step", {"run.id": "run-o5"}) as span:
        assert span is not None
    assert tracer.spans[0].attributes["run.id"] == "run-o5"


def test_artifact_store_verifies_content_identity(tmp_path: Path) -> None:
    local = LocalArtifactStore(tmp_path / "artifacts")
    content = '{"artifact": true}'
    local.put("artifact-o5", content)
    assert local.get("artifact-o5") == content
    digest = hashlib.sha256(content.encode()).hexdigest()
    assert local.verify("artifact-o5", digest)
    with pytest.raises(ArtifactStorageError, match="different content"):
        local.put("artifact-o5", '{"artifact": false}')

    class Body:
        def read(self) -> bytes:
            return content.encode("utf-8")

    class FakeS3:
        def put_object(self, **_: object) -> None:
            pass

        def get_object(self, **_: object) -> dict[str, object]:
            return {"Body": Body()}

    remote = S3ArtifactStore(bucket="o5", client=FakeS3())
    assert remote.get("artifact-o5") == content
    assert remote.verify("artifact-o5", digest)


def test_postgres_pool_settings_are_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    import agent_platform.db as db_module

    captured: dict[str, object] = {}

    def fake_create_engine(url: str, **kwargs: object) -> object:
        captured["url"] = url
        captured.update(kwargs)
        return SimpleNamespace()

    monkeypatch.setattr(db_module, "create_engine", fake_create_engine)
    settings = Settings(
        database_url="postgresql+psycopg://example",
        db_pool_size=7,
        db_max_overflow=11,
        db_pool_timeout=42,
    )
    Database(settings)
    assert captured["pool_size"] == 7
    assert captured["max_overflow"] == 11
    assert captured["pool_timeout"] == 42


def test_database_queue_is_durable_and_fenced_across_instances(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'database-queue.db'}",
        artifact_dir=tmp_path / "artifacts",
    )
    runtime = WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())
    run = runtime.create_legacy_run(
        project_id="database-queue-project",
        script="SCENE 1: Room\nA waits.",
        defer_execution=True,
    )
    first_queue = DatabaseTaskQueue(runtime.database)
    second_queue = DatabaseTaskQueue(Database(settings))
    message = first_queue.enqueue("run.execute", {"run_id": run.run_id}, idempotency_key="db-run")
    leased = second_queue.lease(worker_id="worker-a", visibility_timeout=5, now=_time())
    assert leased is not None
    assert leased.message_id == message.message_id
    with pytest.raises(QueueLeaseError):
        first_queue.ack(
            message.message_id,
            lease_owner="worker-b",
            fencing_token=leased.fencing_token,
            now=_time(1),
        )
    acknowledged = first_queue.ack(
        message.message_id,
        lease_owner="worker-a",
        fencing_token=leased.fencing_token,
        now=_time(1),
    )
    assert acknowledged.status == "succeeded"
