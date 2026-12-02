from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from agent_platform.config import Settings
from agent_platform.db import AuditEventModel, Database
from agent_platform.domain import content_hash
from agent_platform.security import AuthorizationDenied, SecurityService
from agent_platform.tools import ToolDefinition, ToolExecutionError, ToolRegistry


def _security(tmp_path: Path) -> SecurityService:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'o6.db'}",
        artifact_dir=tmp_path / "artifacts",
        auth_enabled=True,
        secret_master_key="o6-local-test-master-key",
    )
    return SecurityService(Database(settings), settings=settings)


def _admin(security: SecurityService, *, suffix: str = "a") -> tuple[str, str]:
    user = security.create_user(f"admin-{suffix}@example.test", f"Admin {suffix}")
    security.ensure_workspace(f"workspace-{suffix}", f"Workspace {suffix}")
    security.add_member(f"workspace-{suffix}", user.id, "admin")
    return user.id, security.issue_token(user.id, f"token-{suffix}")


def test_rbac_is_workspace_scoped_and_does_not_leak_cross_workspace(tmp_path: Path) -> None:
    security = _security(tmp_path)
    alice = security.create_user("alice@example.test", "Alice")
    bob = security.create_user("bob@example.test", "Bob")
    security.ensure_workspace("workspace-a", "A")
    security.ensure_workspace("workspace-b", "B")
    security.add_member("workspace-a", alice.id, "operator")
    security.add_member("workspace-b", bob.id, "operator")

    alice_principal = security.authenticate(security.issue_token(alice.id, "alice"))
    assert alice_principal is not None
    security.authorize(alice_principal, "workspace-a", "project.read")

    with pytest.raises(AuthorizationDenied) as denied:
        security.authorize(alice_principal, "workspace-b", "project.read")
    assert denied.value.not_found is True

    with pytest.raises(AuthorizationDenied) as forbidden:
        security.authorize(alice_principal, "workspace-a", "workflow.publish")
    assert forbidden.value.not_found is False


def test_token_revocation_and_rotation_never_persist_raw_token(tmp_path: Path) -> None:
    security = _security(tmp_path)
    user = security.create_user("token@example.test", "Token User")
    raw = security.issue_token(user.id, "initial")
    assert security.authenticate(raw) is not None
    assert security.revoke_token(raw) is True
    assert security.authenticate(raw) is None

    rotated = security.issue_token(user.id, "rotated")
    assert rotated != raw
    assert security.authenticate(rotated) is not None
    with security.database.session() as session:
        values = [row.token_hash for row in session.query(security.token_model).all()]
    assert raw not in values and rotated not in values


def test_secret_rotation_changes_ciphertext_and_keeps_plaintext_out_of_database(
    tmp_path: Path,
) -> None:
    security = _security(tmp_path)
    user_id, raw = _admin(security)
    principal = security.authenticate(raw)
    assert principal is not None

    first = security.put_secret(principal, "workspace-a", "provider-key", "secret-v1")
    assert security.get_secret(principal, "workspace-a", "provider-key") == "secret-v1"
    second = security.rotate_secret(principal, "workspace-a", "provider-key", "secret-v2")
    assert second.version == first.version + 1
    assert security.get_secret(principal, "workspace-a", "provider-key") == "secret-v2"

    with security.database.session() as session:
        record = session.get(security.secret_model, second.id)
        assert record is not None
        assert "secret-v1" not in record.ciphertext
        assert "secret-v2" not in record.ciphertext


def test_audit_hash_chain_detects_tampering(tmp_path: Path) -> None:
    security = _security(tmp_path)
    user_id, raw = _admin(security)
    principal = security.authenticate(raw)
    assert principal is not None
    security.audit(principal, "workspace.read", "workspace", "workspace-a", {"ok": True})
    security.audit(principal, "project.read", "project", "project-a", {"ok": True})
    assert security.verify_audit_chain() is True

    with security.database.session() as session:
        event = session.query(AuditEventModel).first()
        assert event is not None
        event.payload_json = {"ok": False}
    assert security.verify_audit_chain() is False


def test_api_rejects_cross_workspace_resource_access(tmp_path: Path, monkeypatch) -> None:
    import agent_platform.api as api
    from agent_platform.db import Database
    from agent_platform.providers import FakeModel
    from agent_platform.runtime import WorkflowRuntime

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'api-o6.db'}",
        artifact_dir=tmp_path / "api-artifacts",
        auth_enabled=True,
        secret_master_key="o6-local-test-master-key",
    )
    runtime = WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())
    monkeypatch.setattr(api, "runtime", runtime)
    security = SecurityService(runtime.database, settings=settings)
    alice_id, alice_token = _admin(security, suffix="a")
    bob_id = security.create_user("bob-api@example.test", "Bob API")
    security.ensure_workspace("workspace-b", "Workspace B")
    security.add_member("workspace-b", bob_id.id, "operator")
    bob_token = security.issue_token(bob_id.id, "bob")

    client = TestClient(api.app)
    headers = {"Authorization": f"Bearer {alice_token}"}
    preview = client.post(
        "/api/v1/script-previews",
        headers=headers,
        json={
            "project_id": "o6-project-a",
            "workspace_id": "workspace-a",
            "text": "SCENE 1: Room\nAlice waits.",
        },
    )
    assert preview.status_code == 200
    preview_id = preview.json()["preview_id"]

    cross_workspace = client.get(
        f"/api/v1/script-previews/{preview_id}",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert cross_workspace.status_code == 404
    assert "o6-project-a" not in cross_workspace.text

    unauthorized = client.get(f"/api/v1/script-previews/{preview_id}")
    assert unauthorized.status_code == 401


def test_api_enforces_local_request_limit_and_rate_limit(tmp_path: Path, monkeypatch) -> None:
    import agent_platform.api as api
    from agent_platform.db import Database
    from agent_platform.providers import FakeModel
    from agent_platform.runtime import WorkflowRuntime

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'limits.db'}",
        artifact_dir=tmp_path / "limit-artifacts",
        auth_enabled=True,
        max_request_bytes=32,
        rate_limit_per_minute=1,
        secret_master_key="o6-local-test-master-key",
    )
    runtime = WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())
    monkeypatch.setattr(api, "runtime", runtime)
    api._rate_limit_state.clear()
    client = TestClient(api.app)

    oversized = client.post(
        "/api/v1/script-previews",
        content='{"project_id":"large","text":"this is too large"}',
        headers={"Content-Type": "application/json"},
    )
    assert oversized.status_code == 413
    first = client.get("/api/v1/auth/me")
    second = client.get("/api/v1/auth/me")
    assert first.status_code == 401
    assert second.status_code == 429


def test_cli_token_is_required_and_checked_against_workspace_scope(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    from agent_platform.cli import main as cli_main

    database_url = f"sqlite:///{tmp_path / 'cli-o6.db'}"
    settings = Settings(
        database_url=database_url,
        artifact_dir=tmp_path / "cli-artifacts",
        auth_enabled=True,
        secret_master_key="o6-local-test-master-key",
    )
    security = SecurityService(Database(settings), settings=settings)
    user = security.create_user("cli-o6@example.test", "CLI O6")
    security.ensure_workspace("cli-workspace", "CLI Workspace")
    security.add_member("cli-workspace", user.id, "operator")
    token = security.issue_token(user.id, "cli")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("ARTIFACT_DIR", str(settings.artifact_dir))
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("SECRET_MASTER_KEY", "o6-local-test-master-key")

    assert (
        cli_main(
            [
                "--json",
                "--token",
                token,
                "script",
                "preview",
                "--project-id",
                "cli-project",
                "--workspace-id",
                "cli-workspace",
                "--script",
                "SCENE 1: Room\nAlice waits.",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        cli_main(
            [
                "--json",
                "script",
                "preview",
                "--project-id",
                "cli-project-2",
                "--workspace-id",
                "cli-workspace",
                "--script",
                "SCENE 1: Room\nAlice waits.",
            ]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "forbidden"


def test_bootstrap_issues_admin_token_once_for_local_workspace(tmp_path: Path, monkeypatch) -> None:
    import agent_platform.api as api
    from agent_platform.db import Database
    from agent_platform.providers import FakeModel
    from agent_platform.runtime import WorkflowRuntime

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'bootstrap.db'}",
        artifact_dir=tmp_path / "bootstrap-artifacts",
        auth_enabled=True,
        auth_bootstrap_token="bootstrap-local-only",
        secret_master_key="o6-local-test-master-key",
    )
    runtime = WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())
    monkeypatch.setattr(api, "runtime", runtime)
    client = TestClient(api.app)

    response = client.post(
        "/api/v1/auth/bootstrap",
        headers={"X-Bootstrap-Token": "bootstrap-local-only"},
        json={
            "email": "owner@example.test",
            "display_name": "Owner",
            "workspace_id": "bootstrap-workspace",
            "workspace_name": "Bootstrap Workspace",
        },
    )
    assert response.status_code == 200
    token = response.json()["token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["actor"]["email"] == "owner@example.test"


def test_artifact_and_workflow_publish_paths_are_authorized(tmp_path: Path, monkeypatch) -> None:
    import agent_platform.api as api
    from agent_platform.db import Database
    from agent_platform.providers import FakeModel
    from agent_platform.runtime import WorkflowRuntime

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'resource-o6.db'}",
        artifact_dir=tmp_path / "resource-artifacts",
        auth_enabled=True,
        secret_master_key="o6-local-test-master-key",
    )
    runtime = WorkflowRuntime(database=Database(settings), settings=settings, model=FakeModel())
    monkeypatch.setattr(api, "runtime", runtime)
    security = SecurityService(runtime.database, settings=settings)
    alice_id, alice_token = _admin(security, suffix="a")
    bob = security.create_user("resource-b@example.test", "Resource B")
    security.ensure_workspace("workspace-b", "Workspace B")
    security.add_member("workspace-b", bob.id, "developer")
    bob_token = security.issue_token(bob.id, "resource-b")

    workflow_version = runtime.repository.ensure_defaults(
        ["step"], workflow_name="resource-workflow"
    )
    runtime.repository.ensure_project("artifact-project", "workspace-a")
    run = runtime.repository.create_run(
        run_id="artifact-run",
        project_id="artifact-project",
        workflow_version_id=workflow_version.id,
        input_artifact_id=None,
        input_hash="artifact-input",
        correlation_id="artifact-correlation",
        context={},
        step_names=[],
    )
    artifact = runtime.repository.create_artifact(
        id="artifact-o6",
        run_id=run.id,
        artifact_type="o6-test",
        content_hash=content_hash('{"safe":true}'),
        schema_version="o6.v1",
        content='{"safe":true}',
        parent_artifact_ids=[],
        metadata_json={},
    )
    client = TestClient(api.app)
    allowed = client.get(
        f"/api/v1/artifacts/{artifact.id}",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["content"] == '{"safe":true}'
    denied = client.get(
        f"/api/v1/artifacts/{artifact.id}",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert denied.status_code == 404

    publish = client.post(
        "/api/v1/workflows/published-by-o6/publish",
        headers={"Authorization": f"Bearer {bob_token}"},
        json={"version": "1.0.0", "step_names": ["prepare_input"]},
    )
    assert publish.status_code == 200
    assert publish.json()["workflow_version"]["version"] == "1.0.0"


def test_tool_registry_requires_workspace_permission_when_auth_is_enabled(tmp_path: Path) -> None:
    class ToolInput(BaseModel):
        value: int

    class ToolOutput(BaseModel):
        doubled: int

    security = _security(tmp_path)
    operator = security.create_user("tool-operator@example.test", "Tool Operator")
    reviewer = security.create_user("tool-reviewer@example.test", "Tool Reviewer")
    security.ensure_workspace("tool-workspace", "Tool Workspace")
    security.add_member("tool-workspace", operator.id, "operator")
    security.add_member("tool-workspace", reviewer.id, "reviewer")
    operator_principal = security.authenticate(security.issue_token(operator.id, "operator"))
    reviewer_principal = security.authenticate(security.issue_token(reviewer.id, "reviewer"))
    assert operator_principal is not None and reviewer_principal is not None

    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="double",
            version="1.0.0",
            input_model=ToolInput,
            output_model=ToolOutput,
            handler=lambda item: ToolOutput(doubled=item.value * 2),
        )
    )
    assert (
        registry.execute(
            "double",
            {"value": 3},
            principal=operator_principal,
            security=security,
            workspace_id="tool-workspace",
        )["doubled"]
        == 6
    )
    with pytest.raises(ToolExecutionError) as denied:
        registry.execute(
            "double",
            {"value": 3},
            idempotency_key="reviewer-call",
            principal=reviewer_principal,
            security=security,
            workspace_id="tool-workspace",
        )
    assert denied.value.code == "forbidden"
