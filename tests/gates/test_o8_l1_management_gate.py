from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.providers import FakeModel
from agent_platform.runtime import WorkflowRuntime

SCRIPT = """SCENE 1: Room
角色：A；场景：Room；道具：key。
A enters and waits.

SCENE 2: Hall
角色：B；场景：Hall；道具：lamp。
B opens the door.
"""


def _runtime(tmp_path: Path, name: str) -> WorkflowRuntime:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / f'{name}.db'}",
        artifact_dir=tmp_path / f"{name}-artifacts",
    )
    return WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())


def test_o8_l1_dashboard_is_a_local_workbench_not_a_chat_home(tmp_path, monkeypatch) -> None:
    import agent_platform.api as api

    monkeypatch.setattr(api, "runtime", _runtime(tmp_path, "dashboard"))
    response = TestClient(api.app).get("/")

    assert response.status_code == 200
    for label in (
        "OPC Studio",
        "Projects",
        "Script Preview",
        "Create Preview",
        "Confirm Script Version",
        "Run Timeline",
        "Reviews",
        "Retry Scene",
        "Evidence",
        "Artifacts",
        "Error Inbox",
        "Exports",
    ):
        assert label in response.text
    assert "chat" not in response.text.lower()


def test_o8_l1_project_home_and_export_http_surface(tmp_path, monkeypatch) -> None:
    import agent_platform.api as api

    monkeypatch.setattr(api, "runtime", _runtime(tmp_path, "project"))
    client = TestClient(api.app)

    preview = client.post(
        "/api/v1/script-previews",
        json={
            "project_id": "o8-project",
            "workspace_id": "o8-workspace",
            "project_name": "O8 Demo",
            "title": "Demo Script",
            "text": SCRIPT,
        },
    )
    assert preview.status_code == 200
    preview_id = preview.json()["preview_id"]
    confirmed = client.post(f"/api/v1/script-previews/{preview_id}/confirm")
    assert confirmed.status_code == 200
    script_version_id = confirmed.json()["script_version"]["id"]

    projects = client.get("/api/v1/projects")
    assert projects.status_code == 200
    assert projects.json()["items"][0]["id"] == "o8-project"

    project = client.get("/api/v1/projects/o8-project")
    assert project.status_code == 200
    assert project.json()["project"]["name"] == "O8 Demo"
    assert project.json()["script_versions"][0]["id"] == script_version_id

    created = client.post(
        "/api/v1/runs",
        json={"project_id": "o8-project", "script_version_id": script_version_id},
    )
    assert created.status_code == 200
    run_id = created.json()["run_id"]
    reviews = client.get(f"/api/v1/runs/{run_id}/reviews").json()["items"]
    for review in reviews:
        decision = client.post(
            f"/api/v1/reviews/{review['id']}/approve",
            json={"reviewer": "o8-gate", "comment": "approved"},
        )
        assert decision.status_code == 200

    project_after_run = client.get("/api/v1/projects/o8-project").json()
    assert project_after_run["runs"][0]["id"] == run_id
    assert project_after_run["summary"]["run_count"] == 1

    for format_name, media_type in (
        ("json", "application/json"),
        ("csv", "text/csv"),
        ("html", "text/html"),
    ):
        exported = client.get(f"/api/v1/runs/{run_id}/export/{format_name}")
        assert exported.status_code == 200
        assert exported.headers["content-type"].startswith(media_type)
        assert exported.content

    assert client.get(f"/api/v1/runs/{run_id}/export/unknown").status_code == 422
