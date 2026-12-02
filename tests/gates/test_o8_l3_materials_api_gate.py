"""O8-L3 C3-C5 tests for the read-only materials API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.providers import FakeModel
from agent_platform.runtime import WorkflowRuntime
from agent_platform.security import SecurityService

SCRIPT = """SCENE 1: Studio
角色：Lina；场景：Studio；道具：Ticket。
Lina holds the ticket and waits.

SCENE 2: Street
角色：Lina；场景：Street；道具：Umbrella。
Lina walks into the rain.
"""


def _runtime(tmp_path: Path, name: str, *, auth_enabled: bool = False) -> WorkflowRuntime:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / f'{name}.db'}",
        artifact_dir=tmp_path / f"{name}-artifacts",
        auth_enabled=auth_enabled,
        secret_master_key="o8-l3-local-test-master-key" if auth_enabled else None,
    )
    return WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())


def _create_completed_run(
    client: TestClient,
    *,
    project_id: str,
    workspace_id: str,
    headers: dict[str, str] | None = None,
) -> str:
    preview = client.post(
        "/api/v1/script-previews",
        headers=headers,
        json={
            "project_id": project_id,
            "workspace_id": workspace_id,
            "project_name": "O8-L3 Materials Gate",
            "title": "O8-L3 Materials Script",
            "text": SCRIPT,
        },
    )
    assert preview.status_code == 200, preview.text
    confirmed = client.post(
        f"/api/v1/script-previews/{preview.json()['preview_id']}/confirm", headers=headers
    )
    assert confirmed.status_code == 200, confirmed.text
    created = client.post(
        "/api/v1/runs",
        headers=headers,
        json={
            "project_id": project_id,
            "script_version_id": confirmed.json()["script_version"]["id"],
        },
    )
    assert created.status_code == 200, created.text
    run_id = created.json()["run_id"]
    reviews = client.get(f"/api/v1/runs/{run_id}/reviews", headers=headers)
    assert reviews.status_code == 200, reviews.text
    for review in reviews.json()["items"]:
        approved = client.post(
            f"/api/v1/reviews/{review['id']}/approve",
            headers=headers,
            json={"reviewer": "o8-l3-gate", "comment": "approved"},
        )
        assert approved.status_code == 200, approved.text
    assert client.get(f"/api/v1/runs/{run_id}", headers=headers).json()["run"]["status"] == (
        "completed"
    )
    return run_id


def test_o8_l3_materials_api_is_deterministic_and_read_only(tmp_path: Path, monkeypatch) -> None:
    import agent_platform.api as api

    runtime = _runtime(tmp_path, "materials")
    monkeypatch.setattr(api, "runtime", runtime)
    client = TestClient(api.app)
    run_id = _create_completed_run(
        client, project_id="o8-l3-materials-project", workspace_id="o8-l3-materials-workspace"
    )

    counts_before = runtime.database.table_counts()
    model_calls_before = len(runtime.model.calls)
    first = client.get(f"/api/v1/runs/{run_id}/materials")
    second = client.get(f"/api/v1/runs/{run_id}/materials")
    counts_after = runtime.database.table_counts()

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json() == second.json()
    payload = first.json()
    assert payload["schema_version"] == "materials.v1"
    assert payload["source"]["status"] == "ready"
    assert payload["source"]["projection_hash"]
    assert payload["characters"]
    assert payload["locations"]
    assert payload["props"]
    assert payload["scenes"]
    assert payload["shots"]
    assert counts_after == counts_before
    assert len(runtime.model.calls) == model_calls_before


def test_o8_l3_materials_api_rejects_incomplete_run_without_mutation(
    tmp_path: Path, monkeypatch
) -> None:
    import agent_platform.api as api

    runtime = _runtime(tmp_path, "not-ready")
    monkeypatch.setattr(api, "runtime", runtime)
    client = TestClient(api.app)
    preview = client.post(
        "/api/v1/script-previews",
        json={
            "project_id": "o8-l3-not-ready-project",
            "workspace_id": "o8-l3-not-ready-workspace",
            "text": SCRIPT,
        },
    )
    confirmed = client.post(f"/api/v1/script-previews/{preview.json()['preview_id']}/confirm")
    created = client.post(
        "/api/v1/runs",
        json={
            "project_id": "o8-l3-not-ready-project",
            "script_version_id": confirmed.json()["script_version"]["id"],
        },
    )
    run_id = created.json()["run_id"]
    counts_before = runtime.database.table_counts()

    response = client.get(f"/api/v1/runs/{run_id}/materials")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "materials_projection_not_ready"
    assert runtime.database.table_counts() == counts_before


def test_o8_l3_materials_api_reuses_o6_workspace_authorization(tmp_path: Path, monkeypatch) -> None:
    import agent_platform.api as api

    runtime = _runtime(tmp_path, "auth", auth_enabled=True)
    monkeypatch.setattr(api, "runtime", runtime)
    api._rate_limit_state.clear()
    security = SecurityService(runtime.database, settings=runtime.settings)
    alice = security.create_user("o8-l3-alice@example.test", "O8-L3 Alice")
    security.ensure_workspace("o8-l3-workspace-a", "O8-L3 Workspace A")
    security.add_member("o8-l3-workspace-a", alice.id, "admin")
    alice_token = security.issue_token(alice.id, "o8-l3-alice")

    bob = security.create_user("o8-l3-bob@example.test", "O8-L3 Bob")
    security.ensure_workspace("o8-l3-workspace-b", "O8-L3 Workspace B")
    security.add_member("o8-l3-workspace-b", bob.id, "reviewer")
    bob_token = security.issue_token(bob.id, "o8-l3-bob")

    client = TestClient(api.app)
    alice_headers = {"Authorization": f"Bearer {alice_token}"}
    bob_headers = {"Authorization": f"Bearer {bob_token}"}
    run_id = _create_completed_run(
        client,
        project_id="o8-l3-auth-project",
        workspace_id="o8-l3-workspace-a",
        headers=alice_headers,
    )

    allowed = client.get(f"/api/v1/runs/{run_id}/materials", headers=alice_headers)
    cross_workspace = client.get(f"/api/v1/runs/{run_id}/materials", headers=bob_headers)
    anonymous = client.get(f"/api/v1/runs/{run_id}/materials")

    assert allowed.status_code == 200, allowed.text
    assert cross_workspace.status_code == 404
    assert "o8-l3-auth-project" not in cross_workspace.text
    assert anonymous.status_code == 401
