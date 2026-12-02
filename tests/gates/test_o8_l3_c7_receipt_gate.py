"""O8-L3 C7 offline demonstration gate for the redacted Materials flow."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.providers import FakeModel
from agent_platform.runtime import WorkflowRuntime
from agent_platform.security import SecurityService

SCRIPT = """SCENE 1: Studio
角色：Lina；场景：Studio；道具：Ticket；
Lina steadies the ticket and waits for the morning light.

SCENE 2: Street
角色：Lina；场景：Street；道具：Umbrella；
Lina crosses the wet street and follows the blue sign.

SCENE 3: Door
角色：Lina；场景：Door；道具：Key；
Lina opens the door and steps into a quiet room.
"""


def _runtime(tmp_path: Path) -> WorkflowRuntime:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'o8-l3-c7.db'}",
        artifact_dir=tmp_path / "o8-l3-c7-artifacts",
        auth_enabled=True,
        secret_master_key="o8-l3-c7-local-demo-key",
    )
    return WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())


def test_o8_l3_c7_redacted_demo_flow_and_read_only_receipt(tmp_path: Path, monkeypatch) -> None:
    import agent_platform.api as api

    runtime = _runtime(tmp_path)
    monkeypatch.setattr(api, "runtime", runtime)
    api._rate_limit_state.clear()
    security = SecurityService(runtime.database, settings=runtime.settings)

    owner = security.create_user("o8-l3-c7-owner@example.test", "C7 Owner")
    security.ensure_workspace("o8-l3-c7-workspace-a", "C7 Workspace A")
    security.add_member("o8-l3-c7-workspace-a", owner.id, "admin")
    owner_token = security.issue_token(owner.id, "c7-owner")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    other_user = security.create_user("o8-l3-c7-other@example.test", "C7 Other")
    security.ensure_workspace("o8-l3-c7-workspace-b", "C7 Workspace B")
    security.add_member("o8-l3-c7-workspace-b", other_user.id, "reviewer")
    other_token = security.issue_token(other_user.id, "c7-other")
    other_headers = {"Authorization": f"Bearer {other_token}"}

    client = TestClient(api.app)
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert 'data-view="materials"' in dashboard.text
    assert 'id="materials-scene-filter"' in dashboard.text

    preview = client.post(
        "/api/v1/script-previews",
        headers=owner_headers,
        json={
            "project_id": "o8-l3-c7-project",
            "workspace_id": "o8-l3-c7-workspace-a",
            "project_name": "C7 Redacted Demo",
            "title": "C7 Redacted Script",
            "text": SCRIPT,
        },
    )
    assert preview.status_code == 200, preview.text
    confirmed = client.post(
        f"/api/v1/script-previews/{preview.json()['preview_id']}/confirm",
        headers=owner_headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    created = client.post(
        "/api/v1/runs",
        headers=owner_headers,
        json={
            "project_id": "o8-l3-c7-project",
            "script_version_id": confirmed.json()["script_version"]["id"],
        },
    )
    assert created.status_code == 200, created.text
    run_id = created.json()["run_id"]
    assert created.json()["status"] == "waiting_review"

    reviews = client.get(f"/api/v1/runs/{run_id}/reviews", headers=owner_headers)
    assert reviews.status_code == 200, reviews.text
    review_items = reviews.json()["items"]
    assert len(review_items) == 3
    rejected_scene_id = review_items[1]["scene_id"]
    for index, review in enumerate(review_items):
        path = "reject" if index == 1 else "approve"
        decision = client.post(
            f"/api/v1/reviews/{review['id']}/{path}",
            headers=owner_headers,
            json={
                "reviewer": "c7-local-reviewer",
                "comment": "revise this scene" if path == "reject" else "approved",
            },
        )
        assert decision.status_code == 200, decision.text

    retried = client.post(
        f"/api/v1/runs/{run_id}/retry",
        headers=owner_headers,
        json={"scene_ids": [rejected_scene_id]},
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "waiting_review"
    revise_calls = [
        call for call in runtime.model.calls if call["operation"] == "revise_storyboard"
    ]
    assert len(revise_calls) == 1
    assert revise_calls[0]["scene_ids"] == [rejected_scene_id]

    revised_review = client.get(f"/api/v1/runs/{run_id}/reviews", headers=owner_headers)
    pending = [item for item in revised_review.json()["items"] if item["status"] == "pending"]
    assert [item["scene_id"] for item in pending] == [rejected_scene_id]
    approved = client.post(
        f"/api/v1/reviews/{pending[0]['id']}/approve",
        headers=owner_headers,
        json={"reviewer": "c7-local-reviewer", "comment": "revision approved"},
    )
    assert approved.status_code == 200, approved.text
    assert client.get(f"/api/v1/runs/{run_id}", headers=owner_headers).json()["run"]["status"] == (
        "completed"
    )

    counts_before = runtime.database.table_counts()
    run_events_before = len(runtime.repository.get_events(run_id))
    attempts_before = len(runtime.repository.get_attempts(run_id))
    artifacts_before = len(runtime.repository.get_artifacts(run_id))
    checkpoints_before = counts_before["checkpoints"]
    first = client.get(f"/api/v1/runs/{run_id}/materials", headers=owner_headers)
    second = client.get(f"/api/v1/runs/{run_id}/materials", headers=owner_headers)
    counts_after = runtime.database.table_counts()
    payload = first.json()

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json() == second.json()
    assert payload["schema_version"] == "materials.v1"
    assert payload["source"]["status"] == "ready"
    assert len(payload["scenes"]) == 3
    assert len(payload["characters"]) == 1
    assert len(payload["locations"]) == 3
    assert len(payload["props"]) == 3
    assert len(payload["shots"]) == 3
    assert payload["source"]["projection_hash"]
    selected_scene = payload["scenes"][1]["scene_id"]
    selected_shots = [shot for shot in payload["shots"] if shot["scene_id"] == selected_scene]
    assert len(selected_shots) == 1
    assert counts_after["runs"] == counts_before["runs"]
    assert counts_after["attempts"] == counts_before["attempts"]
    assert counts_after["artifacts"] == counts_before["artifacts"]
    assert counts_after["checkpoints"] == checkpoints_before
    assert len(runtime.repository.get_events(run_id)) == run_events_before
    assert len(runtime.repository.get_attempts(run_id)) == attempts_before
    assert len(runtime.repository.get_artifacts(run_id)) == artifacts_before

    cross_workspace = client.get(f"/api/v1/runs/{run_id}/materials", headers=other_headers)
    assert cross_workspace.status_code == 404
    assert "o8-l3-c7-project" not in cross_workspace.text
