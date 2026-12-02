from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./agent_platform.db"
    artifact_dir: Path = Path("./data/artifacts")
    default_model: str = "fake-v1"
    fake_model_mode: str = "success"
    model_provider: str = "fake"
    log_level: str = "INFO"
    anthropic_api_key: str | None = None
    anthropic_model: str | None = None
    artifact_backend: str = "local"
    s3_bucket: str | None = None
    s3_prefix: str = "artifacts"
    s3_endpoint_url: str | None = None
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    metrics_enabled: bool = True
    otel_enabled: bool = False
    otel_service_name: str = "agent-workflow-platform"
    otel_exporter_otlp_endpoint: str | None = None
    auth_enabled: bool = False
    secret_master_key: str | None = None
    auth_bootstrap_token: str | None = None
    max_request_bytes: int = 1_048_576
    rate_limit_per_minute: int = 120

    @staticmethod
    def _env_bool(name: str, default: bool) -> bool:
        value = os.getenv(name)
        if value is None:
            return default
        return value.strip().lower() in {"1", "true", "yes", "on"}

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            artifact_dir=Path(os.getenv("ARTIFACT_DIR", str(cls.artifact_dir))),
            default_model=os.getenv("DEFAULT_MODEL", cls.default_model),
            fake_model_mode=os.getenv("FAKE_MODEL_MODE", cls.fake_model_mode),
            model_provider=os.getenv("MODEL_PROVIDER", cls.model_provider),
            log_level=os.getenv("LOG_LEVEL", cls.log_level),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
            anthropic_model=os.getenv("ANTHROPIC_MODEL") or None,
            artifact_backend=os.getenv("ARTIFACT_BACKEND", cls.artifact_backend),
            s3_bucket=os.getenv("S3_ARTIFACT_BUCKET") or None,
            s3_prefix=os.getenv("S3_ARTIFACT_PREFIX", cls.s3_prefix),
            s3_endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
            db_pool_size=int(os.getenv("DB_POOL_SIZE", str(cls.db_pool_size))),
            db_max_overflow=int(os.getenv("DB_MAX_OVERFLOW", str(cls.db_max_overflow))),
            db_pool_timeout=int(os.getenv("DB_POOL_TIMEOUT", str(cls.db_pool_timeout))),
            metrics_enabled=cls._env_bool("METRICS_ENABLED", cls.metrics_enabled),
            otel_enabled=cls._env_bool("OTEL_ENABLED", cls.otel_enabled),
            otel_service_name=os.getenv("OTEL_SERVICE_NAME", cls.otel_service_name),
            otel_exporter_otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or None,
            auth_enabled=cls._env_bool("AUTH_ENABLED", cls.auth_enabled),
            secret_master_key=os.getenv("SECRET_MASTER_KEY") or None,
            auth_bootstrap_token=os.getenv("AUTH_BOOTSTRAP_TOKEN") or None,
            max_request_bytes=int(os.getenv("MAX_REQUEST_BYTES", str(cls.max_request_bytes))),
            rate_limit_per_minute=int(
                os.getenv("RATE_LIMIT_PER_MINUTE", str(cls.rate_limit_per_minute))
            ),
        )
