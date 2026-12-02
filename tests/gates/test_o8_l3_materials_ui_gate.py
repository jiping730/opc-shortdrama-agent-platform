"""O8-L3 C6 smoke checks for the read-only Materials management view."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from agent_platform.config import Settings
from agent_platform.db import Database
from agent_platform.providers import FakeModel
from agent_platform.runtime import WorkflowRuntime


def _runtime(tmp_path: Path) -> WorkflowRuntime:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'materials-ui.db'}",
        artifact_dir=tmp_path / "materials-ui-artifacts",
    )
    return WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())


def test_o8_l3_materials_view_is_read_only_and_supports_scene_filter(
    tmp_path: Path, monkeypatch
) -> None:
    import agent_platform.api as api

    monkeypatch.setattr(api, "runtime", _runtime(tmp_path))
    response = TestClient(api.app).get("/")

    assert response.status_code == 200
    html = response.text
    for label in (
        "Materials",
        "Completed Run ID",
        "Scene filter",
        "Load Materials",
        "Projection hash",
        "Characters",
        "Locations",
        "Props",
        "Shots",
    ):
        assert label in html
    assert 'data-view="materials"' in html
    assert "/api/v1/runs/${encodeURIComponent(resolvedRunId)}/materials" in html
    assert "state.materialsSceneId" in html
    assert "Filtering changes the view only." in html
    assert "data-materials-edit" not in html
    assert "data-materials-generate" not in html
    assert "data-materials-delete" not in html
