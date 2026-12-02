from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZipFile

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


def _create_waiting_run(client: TestClient, project_id: str = "o8-l2-project") -> str:
    preview = client.post(
        "/api/v1/script-previews",
        json={
            "project_id": project_id,
            "workspace_id": "o8-l2-workspace",
            "project_name": "O8-L2 Gate",
            "title": "O8-L2 Gate Script",
            "text": SCRIPT,
        },
    )
    assert preview.status_code == 200, preview.text
    confirmed = client.post(f"/api/v1/script-previews/{preview.json()['preview_id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    created = client.post(
        "/api/v1/runs",
        json={
            "project_id": project_id,
            "script_version_id": confirmed.json()["script_version"]["id"],
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["status"] == "waiting_review"
    return created.json()["run_id"]


def test_o8_l2_source_highlight_attempt_and_review_diff_contract(tmp_path, monkeypatch) -> None:
    import agent_platform.api as api

    monkeypatch.setattr(api, "runtime", _runtime(tmp_path, "diff"))
    client = TestClient(api.app)
    run_id = _create_waiting_run(client)

    source = client.get(f"/api/v1/runs/{run_id}/source")
    assert source.status_code == 200, source.text
    source_payload = source.json()
    assert source_payload["script_version"]["content_hash"]
    assert source_payload["source"] == SCRIPT
    for evidence in source_payload["evidence"]:
        assert (
            source_payload["source"][evidence["source_start"] : evidence["source_end"]]
            == (evidence["source_text"])
        )

    reviews = client.get(f"/api/v1/runs/{run_id}/reviews").json()["items"]
    review_ids = [item["id"] for item in reviews]
    batch = client.post(
        f"/api/v1/runs/{run_id}/reviews/batch",
        json={
            "reviewer": "o8-l2-gate",
            "decisions": [
                {"review_id": review_ids[0], "decision": "approve", "comment": "ok"},
                {"review_id": review_ids[1], "decision": "reject", "comment": "revise"},
            ],
        },
    )
    assert batch.status_code == 200, batch.text
    assert [item["status"] for item in batch.json()["items"]] == ["approved", "rejected"]

    retry = client.post(
        f"/api/v1/runs/{run_id}/retry", json={"scene_ids": [reviews[1]["scene_id"]]}
    )
    assert retry.status_code == 200, retry.text
    new_review = next(
        item
        for item in client.get(f"/api/v1/runs/{run_id}/reviews").json()["items"]
        if item["status"] == "pending"
    )
    approved = client.post(
        f"/api/v1/reviews/{new_review['id']}/approve",
        json={"reviewer": "o8-l2-gate", "comment": "fixed"},
    )
    assert approved.status_code == 200, approved.text

    detail = client.get(f"/api/v1/runs/{run_id}").json()
    attempts = detail["attempts"]
    assert len(attempts) > 0
    diff = client.get(
        f"/api/v1/runs/{run_id}/attempt-diff",
        params={
            "left_attempt_id": attempts[0]["id"],
            "right_attempt_id": attempts[-1]["id"],
        },
    )
    assert diff.status_code == 200, diff.text
    assert diff.json()["left"]["attempt_id"] == attempts[0]["id"]
    assert "input_diff" in diff.json()
    assert "output_diff" in diff.json()

    review_diff = client.get(f"/api/v1/runs/{run_id}/review-diff")
    assert review_diff.status_code == 200, review_diff.text
    assert review_diff.json()["scenes"]
    assert any(item["history"] for item in review_diff.json()["scenes"])


def test_o8_l2_delivery_package_is_a_hashed_self_contained_zip(tmp_path, monkeypatch) -> None:
    import agent_platform.api as api

    monkeypatch.setattr(api, "runtime", _runtime(tmp_path, "package"))
    client = TestClient(api.app)
    run_id = _create_waiting_run(client)
    reviews = client.get(f"/api/v1/runs/{run_id}/reviews").json()["items"]
    for review in reviews:
        response = client.post(
            f"/api/v1/reviews/{review['id']}/approve",
            json={"reviewer": "o8-l2-gate", "comment": "approved"},
        )
        assert response.status_code == 200, response.text

    package = client.get(f"/api/v1/runs/{run_id}/delivery-package")
    assert package.status_code == 200, package.text
    assert package.headers["content-type"].startswith("application/zip")
    with ZipFile(__import__("io").BytesIO(package.content)) as archive:
        names = set(archive.namelist())
        expected = {
            "manifest.json",
            "source.txt",
            "script-version.json",
            "scenes.json",
            "storyboard.json",
            "evidence.json",
            "reviews.json",
            "attempts.json",
            "events.json",
            "storyboard.csv",
            "storyboard.html",
        }
        assert names == expected
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["run_id"] == run_id
        assert {item["path"] for item in manifest["files"]} == expected - {"manifest.json"}
        assert json.loads(archive.read("storyboard.json"))["shots"]


def test_o8_l2_batch_review_rejects_cross_run_and_duplicate_decisions(
    tmp_path, monkeypatch
) -> None:
    import agent_platform.api as api

    monkeypatch.setattr(api, "runtime", _runtime(tmp_path, "batch-errors"))
    client = TestClient(api.app)
    first_run = _create_waiting_run(client)
    first_review = client.get(f"/api/v1/runs/{first_run}/reviews").json()["items"][0]
    second_run = _create_waiting_run(client, project_id="o8-l2-second-project")
    cross_run_review = client.get(f"/api/v1/runs/{second_run}/reviews").json()["items"][0]

    duplicate = client.post(
        f"/api/v1/runs/{first_run}/reviews/batch",
        json={
            "reviewer": "o8-l2-gate",
            "decisions": [
                {"review_id": first_review["id"], "decision": "approve"},
                {"review_id": first_review["id"], "decision": "reject"},
            ],
        },
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["detail"]["code"] == "invalid_batch_review"

    cross_run = client.post(
        f"/api/v1/runs/{first_run}/reviews/batch",
        json={
            "reviewer": "o8-l2-gate",
            "decisions": [{"review_id": cross_run_review["id"], "decision": "approve"}],
        },
    )
    assert cross_run.status_code == 404
    assert cross_run.json()["detail"]["code"] == "review_not_found"

    missing = client.post(
        f"/api/v1/runs/{first_run}/reviews/batch",
        json={
            "reviewer": "o8-l2-gate",
            "decisions": [{"review_id": "missing-review", "decision": "approve"}],
        },
    )
    assert missing.status_code == 404


def test_o8_l2_cli_exposes_delivery_package_export() -> None:
    from agent_platform.cli import build_parser

    args = build_parser().parse_args(
        ["export", "package", "--run-id", "run-1", "--output", "exports/run-1.zip"]
    )
    assert args.action == "package"
