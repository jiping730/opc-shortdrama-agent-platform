from __future__ import annotations

import json
import threading
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic
from typing import Any, Iterator, Protocol


class MetricsBackend(Protocol):
    def increment(self, name: str, value: float = 1) -> None: ...

    def observe(self, name: str, value: float) -> None: ...

    def render(self) -> str: ...


def _metric_name(name: str) -> str:
    safe = "".join(
        character if character.isalnum() or character == "_" else "_" for character in name
    )
    return f"agent_workflow_{safe.strip('_')}"


class PrometheusMetricsBackend:
    """Small dependency-free Prometheus text exposition backend."""

    def __init__(self) -> None:
        self._counters: dict[str, float] = {}
        self._observations: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def increment(self, name: str, value: float = 1) -> None:
        if value < 0:
            raise ValueError("counter increments must be non-negative")
        with self._lock:
            metric = _metric_name(name)
            self._counters[metric] = self._counters.get(metric, 0) + value

    def observe(self, name: str, value: float) -> None:
        with self._lock:
            self._observations.setdefault(_metric_name(name), []).append(float(value))

    def render(self) -> str:
        with self._lock:
            counters = dict(self._counters)
            observations = {name: list(values) for name, values in self._observations.items()}
        lines: list[str] = []
        for name in sorted(counters):
            lines.append(f"{name}_total {counters[name]:g}")
        for name in sorted(observations):
            values = observations[name]
            lines.append(f"{name}_count {len(values)}")
            lines.append(f"{name}_sum {sum(values):g}")
        return "\n".join(lines) + ("\n" if lines else "")


@dataclass(frozen=True)
class AlertRule:
    name: str
    metric: str
    threshold: float
    severity: str = "warning"
    message: str | None = None


class InMemoryAlertSink:
    def __init__(self) -> None:
        self.alerts: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def emit(self, alert: dict[str, Any]) -> None:
        with self._lock:
            self.alerts.append(dict(alert))


class LoggingAlertSink:
    def __init__(self, logger: Any) -> None:
        self.logger = logger

    def emit(self, alert: dict[str, Any]) -> None:
        self.logger.error("agent_workflow_alert %s", json.dumps(alert, ensure_ascii=False))


class AlertManager:
    """Evaluate threshold rules and emit one notification per active breach."""

    def __init__(self, rules: list[AlertRule] | tuple[AlertRule, ...], *, sink: Any) -> None:
        self.rules = tuple(rules)
        self.sink = sink
        self._active: set[str] = set()
        self._lock = threading.Lock()

    def evaluate(self, counters: dict[str, float]) -> list[dict[str, Any]]:
        alerts: list[dict[str, Any]] = []
        with self._lock:
            for rule in self.rules:
                value = float(counters.get(rule.metric, 0))
                if value < rule.threshold:
                    self._active.discard(rule.name)
                    continue
                alert = {
                    "name": rule.name,
                    "metric": rule.metric,
                    "value": value,
                    "threshold": rule.threshold,
                    "severity": rule.severity,
                    "message": rule.message or f"{rule.metric} reached {value:g}",
                    "status": "firing",
                }
                if rule.name not in self._active:
                    self._active.add(rule.name)
                    self.sink.emit(alert)
                alerts.append(alert)
        return alerts


class RuntimeMetrics:
    """Thread-safe metrics facade with optional Prometheus and alert backends."""

    def __init__(
        self,
        *,
        backend: MetricsBackend | None = None,
        alert_manager: AlertManager | None = None,
    ) -> None:
        self.counters: Counter[str] = Counter()
        self.durations_ms: dict[str, list[float]] = {}
        self.backend = backend
        self.alert_manager = alert_manager
        self._lock = threading.Lock()

    def increment(self, name: str, value: float = 1) -> None:
        if value < 0:
            raise ValueError("counter increments must be non-negative")
        with self._lock:
            self.counters[name] += value
        if self.backend:
            self.backend.increment(name, value)

    @contextmanager
    def step(self, step_name: str) -> Iterator[None]:
        started = monotonic()
        self.increment("steps.started")
        try:
            yield
        except Exception:
            self.increment("steps.failed")
            raise
        else:
            self.increment("steps.succeeded")
        finally:
            duration = (monotonic() - started) * 1000
            with self._lock:
                self.durations_ms.setdefault(step_name, []).append(duration)
            if self.backend:
                self.backend.observe("step_duration_ms", duration)

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            counters = dict(self.counters)
            durations = {
                name: {"count": len(values), "total": sum(values), "max": max(values)}
                for name, values in self.durations_ms.items()
                if values
            }
        alerts = self.alert_manager.evaluate(counters) if self.alert_manager else []
        return {"counters": counters, "durations_ms": durations, "alerts": alerts}


class RuntimeTracer:
    """Optional OpenTelemetry tracer boundary with a no-op fallback."""

    def __init__(self, tracer: Any | None = None) -> None:
        self.tracer = tracer if tracer is not None else _load_default_tracer()

    @contextmanager
    def span(self, name: str, attributes: dict[str, Any] | None = None) -> Iterator[Any]:
        if self.tracer is None:
            yield None
            return
        with self.tracer.start_as_current_span(name) as span:
            for key, value in (attributes or {}).items():
                if hasattr(span, "set_attribute"):
                    span.set_attribute(key, value)
            yield span


def _load_default_tracer() -> Any | None:
    try:
        from opentelemetry import trace
    except ImportError:
        return None
    return trace.get_tracer("agent-workflow-platform")


def build_runtime_tracer(settings: Any) -> RuntimeTracer:
    if not getattr(settings, "otel_enabled", False):
        return RuntimeTracer(None)
    return RuntimeTracer(_configure_otel(settings))


def _configure_otel(settings: Any) -> Any | None:
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        return None
    resource = Resource.create(
        {"service.name": getattr(settings, "otel_service_name", "agent-workflow-platform")}
    )
    provider = TracerProvider(resource=resource)
    endpoint = getattr(settings, "otel_exporter_otlp_endpoint", None)
    exporter = OTLPSpanExporter(endpoint=endpoint) if endpoint else OTLPSpanExporter()
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return trace.get_tracer("agent-workflow-platform")
