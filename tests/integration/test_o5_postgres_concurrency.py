"""Opt-in PostgreSQL concurrency evidence for O5.

The test is skipped in offline CI.  Set POSTGRES_TEST_DATABASE_URL to a
disposable database before running it; it never points at a user's default DB.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.queue import DatabaseTaskQueue


@pytest.mark.integration
def test_postgres_queue_lease_is_single_owner(tmp_path: Path) -> None:
    url = os.getenv("POSTGRES_TEST_DATABASE_URL")
    if not url:
        pytest.skip("POSTGRES_TEST_DATABASE_URL is not configured")

    settings = Settings(database_url=url, artifact_dir=tmp_path / "artifacts")
    database = Database(settings)
    database.create_all()
    project_id = "o5-concurrency-project"

    from agent_platform.domain import stable_id
    from agent_platform.repository import Repository

    repository = Repository(database)
    repository.ensure_project(project_id, "o5-concurrency-workspace")
    repository.ensure_defaults(
        ["prepare_input"],
        workflow_name="o5-concurrency",
        workflow_version="o5-concurrency-v1",
        workflow_description="isolated queue test",
    )
    repository.create_run(
        run_id=stable_id("o5-concurrency-run"),
        project_id=project_id,
        workflow_version_id=repository.list_workflows()[0][1].id,
        input_artifact_id=None,
        input_hash="o5-concurrency-input",
        correlation_id="o5-concurrency-correlation",
        context={},
        step_names=["prepare_input"],
    )
    queue = DatabaseTaskQueue(database)
    message = queue.enqueue(
        "run.execute", {"run_id": stable_id("o5-concurrency-run")}, idempotency_key="o5-concurrency"
    )

    def lease(worker_no: int):
        return DatabaseTaskQueue(Database(settings)).lease(
            worker_id=f"worker-{worker_no}", visibility_timeout=30
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        leases = list(pool.map(lease, range(8)))
    owned = [item for item in leases if item is not None]
    assert len(owned) == 1
    assert owned[0].message_id == message.message_id
