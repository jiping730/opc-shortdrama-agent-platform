"""Transactional outbox publishing boundary.

The repository owns the outbox rows.  This module only provides the delivery
loop and keeps publication idempotent through the outbox idempotency key.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from agent_platform.repository import Repository


@dataclass(frozen=True)
class OutboxDelivery:
    """Result returned by a sink after accepting an event."""

    deduplicated: bool = False


class OutboxSink(Protocol):
    """Destination contract for an external event sink."""

    def publish(
        self,
        *,
        idempotency_key: str,
        event_type: str,
        aggregate_id: str,
        payload: dict[str, Any],
        correlation_id: str | None,
    ) -> OutboxDelivery: ...


@dataclass(frozen=True)
class OutboxFailure:
    outbox_id: str
    error_code: str
    message: str


@dataclass
class OutboxPublishReport:
    """Operational result for one bounded publisher poll."""

    selected: int = 0
    delivered: int = 0
    deduplicated: int = 0
    failed: int = 0
    pending_after: int = 0
    failures: list[OutboxFailure] = field(default_factory=list)


class OutboxPublisher:
    """Publish pending outbox rows without owning domain state transitions.

    A sink may accept an event and the process may stop before
    ``mark_outbox_published`` commits.  The next poll republishes the same
    idempotency key; a conforming sink must deduplicate it, after which the
    local row can be marked published.
    """

    def __init__(self, repository: Repository, sink: OutboxSink, *, batch_size: int = 100) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        self.repository = repository
        self.sink = sink
        self.batch_size = batch_size

    def publish_once(self) -> OutboxPublishReport:
        pending = self.repository.get_outbox_events(status="pending")[: self.batch_size]
        report = OutboxPublishReport(selected=len(pending))
        for event in pending:
            try:
                delivery = self.sink.publish(
                    idempotency_key=event.idempotency_key,
                    event_type=event.event_type,
                    aggregate_id=event.aggregate_id,
                    payload=dict(event.payload_json or {}),
                    correlation_id=event.correlation_id,
                )
                self.repository.mark_outbox_published(event.id)
            except Exception as exc:
                report.failed += 1
                report.failures.append(
                    OutboxFailure(
                        outbox_id=event.id,
                        error_code="outbox_publish_failed",
                        message=str(exc),
                    )
                )
                continue
            if delivery.deduplicated:
                report.deduplicated += 1
            else:
                report.delivered += 1
        report.pending_after = len(self.repository.get_outbox_events(status="pending"))
        return report
