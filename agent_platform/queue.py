from __future__ import annotations

import json
import sqlite3
import threading
from collections import deque
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from sqlalchemy import select, text

from .db import Database, TaskModel
from .domain import content_hash, stable_id, utcnow
from .observability import RuntimeMetrics


class QueueLeaseError(RuntimeError):
    """Raised when a worker tries to use an expired or fenced lease."""


@dataclass(frozen=True)
class QueueMessage:
    message_id: str
    kind: str
    payload: dict[str, Any]
    status: str
    attempts: int
    idempotency_key: str | None = None
    last_error: str | None = None
    lease_owner: str | None = None
    lease_until: datetime | None = None
    fencing_token: int = 0
    retry_at: datetime | None = None
    dead_letter: bool = False


class TaskQueue(Protocol):
    max_attempts: int

    def enqueue(
        self, kind: str, payload: dict[str, Any], *, idempotency_key: str | None = None
    ) -> QueueMessage: ...

    def lease(
        self,
        *,
        worker_id: str = "local-worker",
        visibility_timeout: float = 60.0,
        now: datetime | None = None,
    ) -> QueueMessage | None: ...

    def heartbeat(
        self,
        message_id: str,
        *,
        lease_owner: str,
        fencing_token: int,
        visibility_timeout: float = 60.0,
        now: datetime | None = None,
    ) -> QueueMessage: ...

    def ack(
        self,
        message_id: str,
        *,
        lease_owner: str | None = None,
        fencing_token: int | None = None,
        now: datetime | None = None,
    ) -> QueueMessage: ...

    def nack(
        self,
        message_id: str,
        error: str,
        *,
        requeue: bool = True,
        lease_owner: str | None = None,
        fencing_token: int | None = None,
        retry_delay: float = 0.0,
        now: datetime | None = None,
    ) -> QueueMessage: ...

    def recover_expired(self, *, now: datetime | None = None) -> list[str]: ...

    def get(self, message_id: str) -> QueueMessage: ...


def _message_id(kind: str, payload: dict[str, Any], idempotency_key: str | None) -> str:
    return stable_id("queue", kind, idempotency_key or content_hash(payload))


def _as_utc(value: datetime | None) -> datetime:
    current = value or utcnow()
    if current.tzinfo is None:
        return current.replace(tzinfo=utcnow().tzinfo)
    return current


def _serialize_time(value: datetime | None) -> str | None:
    return _as_utc(value).isoformat() if value is not None else None


def _parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _validate_visibility_timeout(visibility_timeout: float) -> None:
    if visibility_timeout <= 0:
        raise ValueError("visibility_timeout must be positive")


def _validate_lease(
    current: QueueMessage,
    *,
    lease_owner: str | None,
    fencing_token: int | None,
    now: datetime,
) -> None:
    if current.status != "leased":
        raise QueueLeaseError(f"queue message is not leased: {current.status}")
    if lease_owner is None and fencing_token is None:
        return
    if lease_owner != current.lease_owner or fencing_token != current.fencing_token:
        raise QueueLeaseError("queue lease owner or fencing token does not match")
    if current.lease_until is None or current.lease_until <= now:
        raise QueueLeaseError("queue lease has expired")


class InMemoryTaskQueue:
    """Thread-safe queue with lease, heartbeat and fencing semantics."""

    def __init__(self, *, max_attempts: int = 3) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.max_attempts = max_attempts
        self._lock = threading.RLock()
        self._messages: dict[str, QueueMessage] = {}
        self._ready: deque[str] = deque()
        self._idempotency: dict[str, str] = {}

    def enqueue(
        self, kind: str, payload: dict[str, Any], *, idempotency_key: str | None = None
    ) -> QueueMessage:
        with self._lock:
            if idempotency_key and idempotency_key in self._idempotency:
                return self._messages[self._idempotency[idempotency_key]]
            message = QueueMessage(
                message_id=_message_id(kind, payload, idempotency_key),
                kind=kind,
                payload=dict(payload),
                status="queued",
                attempts=0,
                idempotency_key=idempotency_key,
            )
            existing = self._messages.get(message.message_id)
            if existing is not None:
                return existing
            self._messages[message.message_id] = message
            self._ready.append(message.message_id)
            if idempotency_key:
                self._idempotency[idempotency_key] = message.message_id
            return message

    def _recover_expired_locked(self, now: datetime) -> list[str]:
        recovered: list[str] = []
        for message_id, current in list(self._messages.items()):
            if (
                current.status != "leased"
                or current.lease_until is None
                or current.lease_until > now
            ):
                continue
            if current.attempts >= self.max_attempts:
                updated = replace(
                    current,
                    status="failed",
                    lease_owner=None,
                    lease_until=None,
                    last_error="visibility_timeout_expired",
                    dead_letter=True,
                )
            else:
                updated = replace(
                    current,
                    status="queued",
                    lease_owner=None,
                    lease_until=None,
                    retry_at=None,
                    last_error="visibility_timeout_expired",
                )
                self._ready.append(message_id)
            self._messages[message_id] = updated
            recovered.append(message_id)
        return recovered

    def recover_expired(self, *, now: datetime | None = None) -> list[str]:
        with self._lock:
            return self._recover_expired_locked(_as_utc(now))

    def lease(
        self,
        *,
        worker_id: str = "local-worker",
        visibility_timeout: float = 60.0,
        now: datetime | None = None,
    ) -> QueueMessage | None:
        _validate_visibility_timeout(visibility_timeout)
        current_time = _as_utc(now)
        with self._lock:
            self._recover_expired_locked(current_time)
            for _ in range(len(self._ready)):
                message_id = self._ready.popleft()
                current = self._messages[message_id]
                if current.status != "queued":
                    continue
                if current.retry_at is not None and current.retry_at > current_time:
                    self._ready.append(message_id)
                    continue
                updated = replace(
                    current,
                    status="leased",
                    attempts=current.attempts + 1,
                    lease_owner=worker_id,
                    lease_until=current_time + timedelta(seconds=visibility_timeout),
                    fencing_token=current.fencing_token + 1,
                    retry_at=None,
                )
                self._messages[message_id] = updated
                return updated
            return None

    def heartbeat(
        self,
        message_id: str,
        *,
        lease_owner: str,
        fencing_token: int,
        visibility_timeout: float = 60.0,
        now: datetime | None = None,
    ) -> QueueMessage:
        _validate_visibility_timeout(visibility_timeout)
        current_time = _as_utc(now)
        with self._lock:
            current = self._messages[message_id]
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=current_time,
            )
            updated = replace(
                current,
                lease_until=current_time + timedelta(seconds=visibility_timeout),
            )
            self._messages[message_id] = updated
            return updated

    def ack(
        self,
        message_id: str,
        *,
        lease_owner: str | None = None,
        fencing_token: int | None = None,
        now: datetime | None = None,
    ) -> QueueMessage:
        with self._lock:
            current = self._messages[message_id]
            if current.status == "succeeded" and lease_owner is None and fencing_token is None:
                return current
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=_as_utc(now),
            )
            updated = replace(current, status="succeeded", lease_until=None)
            self._messages[message_id] = updated
            return updated

    def nack(
        self,
        message_id: str,
        error: str,
        *,
        requeue: bool = True,
        lease_owner: str | None = None,
        fencing_token: int | None = None,
        retry_delay: float = 0.0,
        now: datetime | None = None,
    ) -> QueueMessage:
        if retry_delay < 0:
            raise ValueError("retry_delay cannot be negative")
        current_time = _as_utc(now)
        with self._lock:
            current = self._messages[message_id]
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=current_time,
            )
            should_retry = requeue and current.attempts < self.max_attempts
            updated = replace(
                current,
                status="queued" if should_retry else "failed",
                lease_owner=None,
                lease_until=None,
                retry_at=(current_time + timedelta(seconds=retry_delay)) if should_retry else None,
                last_error=error,
                dead_letter=not should_retry,
            )
            self._messages[message_id] = updated
            if should_retry:
                self._ready.append(message_id)
            return updated

    def get(self, message_id: str) -> QueueMessage:
        with self._lock:
            return self._messages[message_id]


class SQLiteTaskQueue:
    """Durable SQLite queue with visibility timeout and fencing tokens."""

    def __init__(self, path: Path, *, max_attempts: int = 3) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_attempts = max_attempts
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS queue_messages (
                    message_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    idempotency_key TEXT UNIQUE,
                    last_error TEXT,
                    lease_owner TEXT,
                    lease_until TEXT,
                    fencing_token INTEGER NOT NULL DEFAULT 0,
                    retry_at TEXT,
                    dead_letter INTEGER NOT NULL DEFAULT 0
                )"""
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(queue_messages)")}
            additions = {
                "lease_owner": "TEXT",
                "lease_until": "TEXT",
                "fencing_token": "INTEGER NOT NULL DEFAULT 0",
                "retry_at": "TEXT",
                "dead_letter": "INTEGER NOT NULL DEFAULT 0",
            }
            for name, definition in additions.items():
                if name not in columns:
                    connection.execute(f"ALTER TABLE queue_messages ADD COLUMN {name} {definition}")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS ix_queue_messages_status "
                "ON queue_messages(status, retry_at, message_id)"
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _from_row(row: sqlite3.Row) -> QueueMessage:
        return QueueMessage(
            message_id=row["message_id"],
            kind=row["kind"],
            payload=json.loads(row["payload_json"]),
            status=row["status"],
            attempts=row["attempts"],
            idempotency_key=row["idempotency_key"],
            last_error=row["last_error"],
            lease_owner=row["lease_owner"],
            lease_until=_parse_time(row["lease_until"]),
            fencing_token=row["fencing_token"] or 0,
            retry_at=_parse_time(row["retry_at"]),
            dead_letter=bool(row["dead_letter"]),
        )

    def enqueue(
        self, kind: str, payload: dict[str, Any], *, idempotency_key: str | None = None
    ) -> QueueMessage:
        message_id = _message_id(kind, payload, idempotency_key)
        with self._connect() as connection:
            if idempotency_key:
                row = connection.execute(
                    "SELECT * FROM queue_messages WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if row:
                    return self._from_row(row)
            row = connection.execute(
                "SELECT * FROM queue_messages WHERE message_id = ?", (message_id,)
            ).fetchone()
            if row:
                return self._from_row(row)
            connection.execute(
                "INSERT INTO queue_messages("
                "message_id, kind, payload_json, status, attempts, idempotency_key, last_error"
                ") VALUES (?, ?, ?, 'queued', 0, ?, NULL)",
                (
                    message_id,
                    kind,
                    json.dumps(payload, ensure_ascii=False, sort_keys=True),
                    idempotency_key,
                ),
            )
        return self.get(message_id)

    def recover_expired(self, *, now: datetime | None = None) -> list[str]:
        current_time = _as_utc(now)
        recovered: list[str] = []
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                "SELECT * FROM queue_messages WHERE status = 'leased' "
                "AND lease_until IS NOT NULL AND lease_until <= ?",
                (_serialize_time(current_time),),
            ).fetchall()
            for row in rows:
                message_id = row["message_id"]
                recovered.append(message_id)
                if row["attempts"] >= self.max_attempts:
                    connection.execute(
                        "UPDATE queue_messages SET status='failed', lease_owner=NULL, "
                        "lease_until=NULL, last_error=?, dead_letter=1 WHERE message_id=?",
                        ("visibility_timeout_expired", message_id),
                    )
                else:
                    connection.execute(
                        "UPDATE queue_messages SET status='queued', lease_owner=NULL, "
                        "lease_until=NULL, retry_at=NULL, last_error=? WHERE message_id=?",
                        ("visibility_timeout_expired", message_id),
                    )
            connection.commit()
        return recovered

    def lease(
        self,
        *,
        worker_id: str = "local-worker",
        visibility_timeout: float = 60.0,
        now: datetime | None = None,
    ) -> QueueMessage | None:
        _validate_visibility_timeout(visibility_timeout)
        current_time = _as_utc(now)
        self.recover_expired(now=current_time)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM queue_messages WHERE status = 'queued' "
                "AND (retry_at IS NULL OR retry_at <= ?) "
                "ORDER BY message_id LIMIT 1",
                (_serialize_time(current_time),),
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            fencing_token = (row["fencing_token"] or 0) + 1
            lease_until = current_time + timedelta(seconds=visibility_timeout)
            connection.execute(
                "UPDATE queue_messages SET status='leased', attempts=attempts+1, "
                "lease_owner=?, lease_until=?, fencing_token=?, retry_at=NULL "
                "WHERE message_id=? AND status='queued'",
                (
                    worker_id,
                    _serialize_time(lease_until),
                    fencing_token,
                    row["message_id"],
                ),
            )
            updated = connection.execute(
                "SELECT * FROM queue_messages WHERE message_id = ?", (row["message_id"],)
            ).fetchone()
            connection.commit()
            return self._from_row(updated)

    def heartbeat(
        self,
        message_id: str,
        *,
        lease_owner: str,
        fencing_token: int,
        visibility_timeout: float = 60.0,
        now: datetime | None = None,
    ) -> QueueMessage:
        _validate_visibility_timeout(visibility_timeout)
        current_time = _as_utc(now)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM queue_messages WHERE message_id = ?", (message_id,)
            ).fetchone()
            if row is None:
                connection.rollback()
                raise KeyError(message_id)
            current = self._from_row(row)
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=current_time,
            )
            connection.execute(
                "UPDATE queue_messages SET lease_until=? WHERE message_id=?",
                (_serialize_time(current_time + timedelta(seconds=visibility_timeout)), message_id),
            )
            connection.commit()
        return self.get(message_id)

    def ack(
        self,
        message_id: str,
        *,
        lease_owner: str | None = None,
        fencing_token: int | None = None,
        now: datetime | None = None,
    ) -> QueueMessage:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM queue_messages WHERE message_id = ?", (message_id,)
            ).fetchone()
            if row is None:
                connection.rollback()
                raise KeyError(message_id)
            current = self._from_row(row)
            if current.status == "succeeded" and lease_owner is None and fencing_token is None:
                connection.commit()
                return current
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=_as_utc(now),
            )
            connection.execute(
                "UPDATE queue_messages SET status='succeeded', lease_until=NULL WHERE message_id=?",
                (message_id,),
            )
            connection.commit()
        return self.get(message_id)

    def nack(
        self,
        message_id: str,
        error: str,
        *,
        requeue: bool = True,
        lease_owner: str | None = None,
        fencing_token: int | None = None,
        retry_delay: float = 0.0,
        now: datetime | None = None,
    ) -> QueueMessage:
        if retry_delay < 0:
            raise ValueError("retry_delay cannot be negative")
        current_time = _as_utc(now)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM queue_messages WHERE message_id = ?", (message_id,)
            ).fetchone()
            if row is None:
                connection.rollback()
                raise KeyError(message_id)
            current = self._from_row(row)
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=current_time,
            )
            should_retry = requeue and current.attempts < self.max_attempts
            connection.execute(
                "UPDATE queue_messages SET status=?, lease_owner=NULL, lease_until=NULL, "
                "retry_at=?, last_error=?, dead_letter=? WHERE message_id=?",
                (
                    "queued" if should_retry else "failed",
                    _serialize_time(current_time + timedelta(seconds=retry_delay))
                    if should_retry
                    else None,
                    error,
                    0 if should_retry else 1,
                    message_id,
                ),
            )
            connection.commit()
        return self.get(message_id)

    def get(self, message_id: str) -> QueueMessage:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM queue_messages WHERE message_id = ?", (message_id,)
            ).fetchone()
            if row is None:
                raise KeyError(message_id)
            return self._from_row(row)


class DatabaseTaskQueue:
    """Database-backed queue for PostgreSQL or SQLite worker deployments."""

    def __init__(self, database: Database, *, max_attempts: int = 3) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.database = database
        self.max_attempts = max_attempts

    @staticmethod
    def _from_task(task: TaskModel) -> QueueMessage:
        return QueueMessage(
            message_id=task.id,
            kind=task.name,
            payload=dict(task.payload_json or {}),
            status=task.status,
            attempts=task.attempts,
            idempotency_key=task.idempotency_key,
            last_error=task.last_error,
            lease_owner=task.lease_owner,
            lease_until=_as_utc(task.lease_until) if task.lease_until else None,
            fencing_token=task.fencing_token,
            retry_at=_as_utc(task.retry_at) if task.retry_at else None,
            dead_letter=task.dead_letter,
        )

    def _begin_transaction(self, session: Any) -> None:
        if self.database.engine.dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))

    def enqueue(
        self, kind: str, payload: dict[str, Any], *, idempotency_key: str | None = None
    ) -> QueueMessage:
        run_id = payload.get("run_id")
        if not run_id:
            raise ValueError("database queue messages require payload.run_id")
        message_id = _message_id(kind, payload, idempotency_key)
        with self.database.session() as session:
            existing = session.get(TaskModel, message_id)
            if existing is None and idempotency_key:
                existing = session.execute(
                    select(TaskModel).where(TaskModel.idempotency_key == idempotency_key)
                ).scalar_one_or_none()
            if existing is not None:
                return self._from_task(existing)
            task = TaskModel(
                id=message_id,
                run_id=str(run_id),
                name=kind,
                status="queued",
                payload_json=dict(payload),
                idempotency_key=idempotency_key or message_id,
            )
            session.add(task)
            session.flush()
            return self._from_task(task)

    def recover_expired(self, *, now: datetime | None = None) -> list[str]:
        current_time = _as_utc(now)
        recovered: list[str] = []
        with self.database.session() as session:
            self._begin_transaction(session)
            tasks = session.execute(
                select(TaskModel).where(
                    TaskModel.status == "leased",
                    TaskModel.lease_until.is_not(None),
                    TaskModel.lease_until <= current_time,
                )
            ).scalars()
            for task in tasks:
                recovered.append(task.id)
                if task.attempts >= self.max_attempts:
                    task.status = "failed"
                    task.dead_letter = True
                    task.last_error = "visibility_timeout_expired"
                else:
                    task.status = "queued"
                    task.retry_at = None
                    task.last_error = "visibility_timeout_expired"
                task.lease_owner = None
                task.lease_until = None
            session.flush()
        return recovered

    def lease(
        self,
        *,
        worker_id: str = "database-worker",
        visibility_timeout: float = 60.0,
        now: datetime | None = None,
    ) -> QueueMessage | None:
        _validate_visibility_timeout(visibility_timeout)
        current_time = _as_utc(now)
        self.recover_expired(now=current_time)
        with self.database.session() as session:
            self._begin_transaction(session)
            statement = (
                select(TaskModel)
                .where(
                    TaskModel.status == "queued",
                    (TaskModel.retry_at.is_(None) | (TaskModel.retry_at <= current_time)),
                )
                .order_by(TaskModel.created_at, TaskModel.id)
                .limit(1)
            )
            if self.database.engine.dialect.name == "postgresql":
                statement = statement.with_for_update(skip_locked=True)
            task = session.execute(statement).scalar_one_or_none()
            if task is None:
                return None
            task.status = "leased"
            task.attempts += 1
            task.lease_owner = worker_id
            task.lease_until = current_time + timedelta(seconds=visibility_timeout)
            task.fencing_token += 1
            task.retry_at = None
            session.flush()
            return self._from_task(task)

    def heartbeat(
        self,
        message_id: str,
        *,
        lease_owner: str,
        fencing_token: int,
        visibility_timeout: float = 60.0,
        now: datetime | None = None,
    ) -> QueueMessage:
        _validate_visibility_timeout(visibility_timeout)
        current_time = _as_utc(now)
        with self.database.session() as session:
            self._begin_transaction(session)
            task = session.get(TaskModel, message_id)
            if task is None:
                raise KeyError(message_id)
            current = self._from_task(task)
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=current_time,
            )
            task.lease_until = current_time + timedelta(seconds=visibility_timeout)
            session.flush()
            return self._from_task(task)

    def ack(
        self,
        message_id: str,
        *,
        lease_owner: str | None = None,
        fencing_token: int | None = None,
        now: datetime | None = None,
    ) -> QueueMessage:
        with self.database.session() as session:
            self._begin_transaction(session)
            task = session.get(TaskModel, message_id)
            if task is None:
                raise KeyError(message_id)
            current = self._from_task(task)
            if current.status == "succeeded" and lease_owner is None and fencing_token is None:
                return current
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=_as_utc(now),
            )
            task.status = "succeeded"
            task.lease_until = None
            session.flush()
            return self._from_task(task)

    def nack(
        self,
        message_id: str,
        error: str,
        *,
        requeue: bool = True,
        lease_owner: str | None = None,
        fencing_token: int | None = None,
        retry_delay: float = 0.0,
        now: datetime | None = None,
    ) -> QueueMessage:
        if retry_delay < 0:
            raise ValueError("retry_delay cannot be negative")
        current_time = _as_utc(now)
        with self.database.session() as session:
            self._begin_transaction(session)
            task = session.get(TaskModel, message_id)
            if task is None:
                raise KeyError(message_id)
            current = self._from_task(task)
            _validate_lease(
                current,
                lease_owner=lease_owner,
                fencing_token=fencing_token,
                now=current_time,
            )
            should_retry = requeue and current.attempts < self.max_attempts
            task.status = "queued" if should_retry else "failed"
            task.lease_owner = None
            task.lease_until = None
            task.retry_at = current_time + timedelta(seconds=retry_delay) if should_retry else None
            task.last_error = error
            task.dead_letter = not should_retry
            session.flush()
            return self._from_task(task)

    def get(self, message_id: str) -> QueueMessage:
        with self.database.session() as session:
            task = session.get(TaskModel, message_id)
            if task is None:
                raise KeyError(message_id)
            return self._from_task(task)


class LocalWorker:
    """Executes deferred Runtime runs with fenced acknowledgement and metrics."""

    def __init__(
        self,
        runtime: Any,
        queue: TaskQueue,
        *,
        worker_id: str | None = None,
        visibility_timeout: float = 60.0,
        retry_backoff_seconds: float = 1.0,
    ) -> None:
        self.runtime = runtime
        self.queue = queue
        self.worker_id = worker_id or f"local-worker-{uuid4().hex[:8]}"
        self.visibility_timeout = visibility_timeout
        self.retry_backoff_seconds = retry_backoff_seconds
        self.metrics = RuntimeMetrics()

    def enqueue_run(self, run_id: str, *, idempotency_key: str | None = None) -> QueueMessage:
        return self.queue.enqueue(
            "run.execute", {"run_id": run_id}, idempotency_key=idempotency_key or run_id
        )

    def heartbeat(
        self,
        message: QueueMessage,
        *,
        visibility_timeout: float | None = None,
        now: datetime | None = None,
    ) -> QueueMessage:
        if message.lease_owner != self.worker_id:
            raise QueueLeaseError("message is owned by another worker")
        return self.queue.heartbeat(
            message.message_id,
            lease_owner=self.worker_id,
            fencing_token=message.fencing_token,
            visibility_timeout=visibility_timeout or self.visibility_timeout,
            now=now,
        )

    def run_once(self) -> Any | None:
        self.queue.recover_expired()
        message = self.queue.lease(
            worker_id=self.worker_id,
            visibility_timeout=self.visibility_timeout,
        )
        if message is None:
            return None
        if message.kind != "run.execute" or not message.payload.get("run_id"):
            self.queue.nack(
                message.message_id,
                "unsupported queue message",
                requeue=False,
                lease_owner=self.worker_id,
                fencing_token=message.fencing_token,
            )
            raise ValueError(f"unsupported queue message: {message.kind}")
        try:
            with self.metrics.step("worker.run"):
                result = self.runtime.execute_run(message.payload["run_id"])
        except Exception as exc:
            retryable = message.attempts < getattr(self.queue, "max_attempts", 3)
            self.queue.nack(
                message.message_id,
                str(exc),
                requeue=retryable,
                lease_owner=self.worker_id,
                fencing_token=message.fencing_token,
                retry_delay=self.retry_backoff_seconds * (2 ** max(message.attempts - 1, 0)),
            )
            raise
        self.queue.ack(
            message.message_id,
            lease_owner=self.worker_id,
            fencing_token=message.fencing_token,
        )
        return result
