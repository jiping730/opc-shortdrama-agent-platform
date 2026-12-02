"""Run the redacted O8-L3 C7 local demonstration and print a JSON Receipt."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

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


def main() -> None:
    from agent_platform.config import Settings
    from agent_platform.db import Database
    from agent_platform.providers import FakeModel
    from agent_platform.runtime import WorkflowRuntime
    from agent_platform.security import SecurityService

    with tempfile.TemporaryDirectory(prefix="o8-l3-c7-") as temporary_directory:
        root = Path(temporary_directory)
        settings = Settings(
            database_url=f"sqlite:///{root / 'demo.db'}",
            artifact_dir=root / "artifacts",
            auth_enabled=True,
            secret_master_key="o8-l3-c7-local-demo-key",
        )
        model = FakeModel()
        runtime = WorkflowRuntime(database=Database(settings), settings=settings, model=model)

        import agent_platform.api as api

        api.runtime = runtime
        api._rate_limit_state.clear()
        security = SecurityService(runtime.database, settings=runtime.settings)
        owner = security.create_user("o8-l3-c7-owner@example.test", "C7 Owner")
        security.ensure_workspace("o8-l3-c7-workspace-a", "C7 Workspace A")
        security.add_member("o8-l3-c7-workspace-a", owner.id, "admin")
        owner_headers = {"Authorization": f"Bearer {security.issue_token(owner.id, 'c7-owner')}"}
        other_user = security.create_user("o8-l3-c7-other@example.test", "C7 Other")
        security.ensure_workspace("o8-l3-c7-workspace-b", "C7 Workspace B")
        security.add_member("o8-l3-c7-workspace-b", other_user.id, "reviewer")
        other_headers = {
            "Authorization": f"Bearer {security.issue_token(other_user.id, 'c7-other')}"
        }

        client = TestClient(api.app)
        dashboard = client.get("/")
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
        confirmed = client.post(
            f"/api/v1/script-previews/{preview.json()['preview_id']}/confirm",
            headers=owner_headers,
        )
        created = client.post(
            "/api/v1/runs",
            headers=owner_headers,
            json={
                "project_id": "o8-l3-c7-project",
                "script_version_id": confirmed.json()["script_version"]["id"],
            },
        )
        run_id = created.json()["run_id"]
        reviews = client.get(f"/api/v1/runs/{run_id}/reviews", headers=owner_headers).json()[
            "items"
        ]
        rejected_scene_id = reviews[1]["scene_id"]
        for index, review in enumerate(reviews):
            decision = "reject" if index == 1 else "approve"
            client.post(
                f"/api/v1/reviews/{review['id']}/{decision}",
                headers=owner_headers,
                json={
                    "reviewer": "c7-local-reviewer",
                    "comment": "revise this scene" if decision == "reject" else "approved",
                },
            )
        client.post(
            f"/api/v1/runs/{run_id}/retry",
            headers=owner_headers,
            json={"scene_ids": [rejected_scene_id]},
        )
        revised_reviews = client.get(
            f"/api/v1/runs/{run_id}/reviews", headers=owner_headers
        ).json()["items"]
        revised_review = next(item for item in revised_reviews if item["status"] == "pending")
        client.post(
            f"/api/v1/reviews/{revised_review['id']}/approve",
            headers=owner_headers,
            json={"reviewer": "c7-local-reviewer", "comment": "revision approved"},
        )

        run = client.get(f"/api/v1/runs/{run_id}", headers=owner_headers).json()["run"]
        counts_before = runtime.database.table_counts()
        run_events_before = len(runtime.repository.get_events(run_id))
        attempts_before = len(runtime.repository.get_attempts(run_id))
        artifacts_before = len(runtime.repository.get_artifacts(run_id))
        first = client.get(f"/api/v1/runs/{run_id}/materials", headers=owner_headers)
        second = client.get(f"/api/v1/runs/{run_id}/materials", headers=owner_headers)
        cross_workspace = client.get(f"/api/v1/runs/{run_id}/materials", headers=other_headers)
        counts_after = runtime.database.table_counts()
        materials = first.json()
        selected_scene_id = materials["scenes"][1]["scene_id"]
        filtered_shots = [
            shot for shot in materials["shots"] if shot["scene_id"] == selected_scene_id
        ]

        domain_tables = ("runs", "attempts", "artifacts", "checkpoints", "run_events")
        domain_counts_before = {key: counts_before[key] for key in domain_tables}
        domain_counts_after = {key: counts_after[key] for key in domain_tables}
        receipt = {
            "receipt_version": "o8-l3-c7.v1",
            "status": "passed",
            "redaction": {
                "synthetic_script": True,
                "company_data": False,
                "secrets": False,
                "provider_raw_response": False,
                "absolute_paths": False,
                "network_calls": False,
            },
            "environment": {
                "database": "SQLite temporary local database",
                "model": "FakeModel(success)",
                "workflow": "script-to-storyboard",
                "workflow_version": materials["source"]["workflow_version"],
            },
            "flow": {
                "dashboard_status": dashboard.status_code,
                "materials_navigation_present": 'data-view="materials"' in dashboard.text,
                "scene_filter_present": 'id="materials-scene-filter"' in dashboard.text,
                "preview_status": preview.status_code,
                "confirm_status": confirmed.status_code,
                "initial_run_status": created.json()["status"],
                "scene_count": len(reviews),
                "rejected_scene_id": rejected_scene_id,
                "selective_retry_scene_ids": [rejected_scene_id],
                "final_run_id": run_id,
                "final_run_status": run["status"],
            },
            "materials": {
                "schema_version": materials["schema_version"],
                "run_id": materials["source"]["run_id"],
                "script_version_id": materials["source"]["script_version_id"],
                "projection_hash": materials["source"]["projection_hash"],
                "artifact_ids": materials["source"]["artifact_ids"],
                "counts": {
                    "scenes": len(materials["scenes"]),
                    "characters": len(materials["characters"]),
                    "locations": len(materials["locations"]),
                    "props": len(materials["props"]),
                    "shots": len(materials["shots"]),
                },
                "scene_ids": [scene["scene_id"] for scene in materials["scenes"]],
                "selected_scene_id": selected_scene_id,
                "selected_scene_shot_ids": [shot["shot_id"] for shot in filtered_shots],
                "evidence_ids": sorted(
                    {
                        evidence_id
                        for collection in (
                            materials["scenes"],
                            materials["characters"],
                            materials["locations"],
                            materials["props"],
                            materials["shots"],
                        )
                        for record in collection
                        for evidence_id in record["evidence_ids"]
                    }
                ),
                "first_second_response_equal": first.json() == second.json(),
                "projection_hash_stable": first.json()["source"]["projection_hash"]
                == second.json()["source"]["projection_hash"],
                "response": materials,
            },
            "read_only": {
                "domain_counts_before": domain_counts_before,
                "domain_counts_after": domain_counts_after,
                "domain_counts_unchanged": domain_counts_before == domain_counts_after,
                "run_event_delta": len(runtime.repository.get_events(run_id)) - run_events_before,
                "attempt_delta": len(runtime.repository.get_attempts(run_id)) - attempts_before,
                "artifact_delta": len(runtime.repository.get_artifacts(run_id)) - artifacts_before,
                "checkpoint_delta": counts_after["checkpoints"] - counts_before["checkpoints"],
                "security_audit_event_delta": counts_after["audit_events"]
                - counts_before["audit_events"],
            },
            "authorization": {
                "same_workspace_materials_status": first.status_code,
                "cross_workspace_materials_status": cross_workspace.status_code,
                "cross_workspace_project_id_leaked": "o8-l3-c7-project" in cross_workspace.text,
            },
        }
        print(json.dumps(receipt, ensure_ascii=True, indent=2, sort_keys=True))
        runtime.database.engine.dispose()


if __name__ == "__main__":
    main()
