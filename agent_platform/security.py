"""Local authentication, authorization, secret and audit primitives for O6.

The module deliberately keeps the security boundary inside the modular monolith.
API tokens are bearer credentials for local use; only their hashes are persisted.
The secret codec is a small authenticated local envelope used for offline
development. A production deployment should replace it with a managed secret
store through the same service boundary.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import timedelta, timezone
from typing import Any

from sqlalchemy import desc, select

from .config import Settings
from .db import (
    ApiTokenModel,
    ArtifactModel,
    AuditEventModel,
    Database,
    ImportPreviewModel,
    PermissionModel,
    ProjectModel,
    ReviewTaskModel,
    RoleModel,
    RolePermissionModel,
    RunModel,
    ScriptVersionModel,
    SecretRecordModel,
    UserModel,
    WorkspaceMemberModel,
    WorkspaceModel,
)
from .domain import content_hash, stable_id, utcnow

PERMISSIONS = {
    "workspace.read": "Read workspace metadata",
    "workspace.manage": "Manage workspace membership and settings",
    "project.read": "Read project resources",
    "project.write": "Create or change project input",
    "project.run": "Create and control workflow runs",
    "project.export": "Export project artifacts",
    "artifact.read": "Read project artifacts",
    "review.read": "Read review tasks",
    "review.decide": "Approve or reject review tasks",
    "workflow.read": "Read registered workflows",
    "workflow.publish": "Publish workflow versions",
    "error.read": "Read the error inbox",
    "audit.read": "Read security audit events",
    "secret.read": "Read injected secret metadata and values",
    "secret.manage": "Create and rotate injected secrets",
    "token.manage": "Issue and revoke API tokens",
    "tool.invoke": "Invoke registered tools",
}

ROLE_PERMISSIONS = {
    "admin": set(PERMISSIONS),
    "operator": {
        "workspace.read",
        "project.read",
        "project.write",
        "project.run",
        "project.export",
        "artifact.read",
        "review.read",
        "workflow.read",
        "error.read",
        "tool.invoke",
    },
    "reviewer": {
        "workspace.read",
        "project.read",
        "artifact.read",
        "review.read",
        "review.decide",
        "workflow.read",
    },
    "developer": {
        "workspace.read",
        "project.read",
        "project.write",
        "project.run",
        "project.export",
        "artifact.read",
        "review.read",
        "workflow.read",
        "workflow.publish",
        "error.read",
        "tool.invoke",
    },
    "auditor": {
        "workspace.read",
        "project.read",
        "artifact.read",
        "review.read",
        "workflow.read",
        "error.read",
        "audit.read",
    },
}


class SecurityError(Exception):
    """Base security failure."""


class SecretConfigurationError(SecurityError):
    """Raised when local secret encryption is not configured."""


class AuthorizationDenied(SecurityError):
    def __init__(self, message: str = "permission denied", *, not_found: bool = False) -> None:
        super().__init__(message)
        self.not_found = not_found


@dataclass(frozen=True)
class AuditActor:
    actor_id: str
    actor_type: str = "user"
    token_id: str | None = None


@dataclass(frozen=True)
class Principal:
    user_id: str
    email: str
    display_name: str
    token_id: str

    @property
    def actor(self) -> AuditActor:
        return AuditActor(self.user_id, "user", self.token_id)


class _LocalSecretCodec:
    """Authenticated local envelope; replace with a managed KMS in production."""

    key_version = "local-hmac-stream-v1"

    def __init__(self, master_key: str | None) -> None:
        if not master_key:
            raise SecretConfigurationError("SECRET_MASTER_KEY is required for secret storage")
        self.key = hashlib.pbkdf2_hmac(
            "sha256", master_key.encode("utf-8"), b"agent-platform-o6", 120_000, 32
        )

    def _stream(self, nonce: bytes, length: int) -> bytes:
        chunks: list[bytes] = []
        counter = 0
        while sum(len(item) for item in chunks) < length:
            chunks.append(
                hmac.new(self.key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
            )
            counter += 1
        return b"".join(chunks)[:length]

    def encrypt(self, plaintext: str) -> str:
        nonce = secrets.token_bytes(16)
        raw = plaintext.encode("utf-8")
        ciphertext = bytes(left ^ right for left, right in zip(raw, self._stream(nonce, len(raw))))
        tag = hmac.new(self.key, nonce + ciphertext, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")

    def decrypt(self, encoded: str) -> str:
        packed = base64.urlsafe_b64decode(encoded.encode("ascii"))
        nonce, tag, ciphertext = packed[:16], packed[16:48], packed[48:]
        expected = hmac.new(self.key, nonce + ciphertext, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            raise SecretConfigurationError("secret integrity check failed")
        stream = self._stream(nonce, len(ciphertext))
        return bytes(left ^ right for left, right in zip(ciphertext, stream)).decode("utf-8")


class SecurityService:
    """O6 identity, RBAC, local secret and tamper-evident audit service."""

    token_model = ApiTokenModel
    secret_model = SecretRecordModel

    def __init__(self, database: Database, *, settings: Settings | None = None) -> None:
        self.database = database
        self.settings = settings or database.settings
        self.database.create_all()
        self.ensure_defaults()

    def ensure_defaults(self) -> None:
        with self.database.session() as session:
            for name, description in PERMISSIONS.items():
                permission = session.execute(
                    select(PermissionModel).where(PermissionModel.name == name)
                ).scalar_one_or_none()
                if permission is None:
                    session.add(
                        PermissionModel(
                            id=stable_id("permission", name), name=name, description=description
                        )
                    )
            session.flush()
            permissions = {
                item.name: item for item in session.execute(select(PermissionModel)).scalars()
            }
            for role_name, permission_names in ROLE_PERMISSIONS.items():
                role = session.execute(
                    select(RoleModel).where(RoleModel.name == role_name)
                ).scalar_one_or_none()
                if role is None:
                    role = RoleModel(
                        id=stable_id("role", role_name),
                        name=role_name,
                        description=f"Built-in {role_name} role",
                    )
                    session.add(role)
                    session.flush()
                existing = {
                    item.permission_id
                    for item in session.execute(
                        select(RolePermissionModel).where(RolePermissionModel.role_id == role.id)
                    ).scalars()
                }
                for permission_name in permission_names:
                    permission_id = permissions[permission_name].id
                    if permission_id not in existing:
                        session.add(
                            RolePermissionModel(
                                id=stable_id("role-permission", role.id, permission_id),
                                role_id=role.id,
                                permission_id=permission_id,
                            )
                        )

    def create_user(self, email: str, display_name: str) -> UserModel:
        normalized = email.strip().lower()
        if not normalized or "@" not in normalized:
            raise ValueError("a valid email is required")
        with self.database.session() as session:
            existing = session.execute(
                select(UserModel).where(UserModel.email == normalized)
            ).scalar_one_or_none()
            if existing is not None:
                return existing
            user = UserModel(
                id=stable_id("user", normalized),
                email=normalized,
                display_name=display_name.strip() or normalized,
            )
            session.add(user)
            session.flush()
            return user

    def ensure_workspace(self, workspace_id: str, name: str) -> WorkspaceModel:
        with self.database.session() as session:
            workspace = session.get(WorkspaceModel, workspace_id)
            if workspace is None:
                workspace = WorkspaceModel(id=workspace_id, name=name.strip() or workspace_id)
                session.add(workspace)
                session.flush()
            return workspace

    def add_member(self, workspace_id: str, user_id: str, role_name: str) -> WorkspaceMemberModel:
        if role_name not in ROLE_PERMISSIONS:
            raise ValueError(f"unknown role: {role_name}")
        with self.database.session() as session:
            if session.get(WorkspaceModel, workspace_id) is None:
                raise KeyError(workspace_id)
            if session.get(UserModel, user_id) is None:
                raise KeyError(user_id)
            role = session.execute(
                select(RoleModel).where(RoleModel.name == role_name)
            ).scalar_one()
            member = session.execute(
                select(WorkspaceMemberModel).where(
                    WorkspaceMemberModel.workspace_id == workspace_id,
                    WorkspaceMemberModel.user_id == user_id,
                )
            ).scalar_one_or_none()
            if member is None:
                member = WorkspaceMemberModel(
                    id=stable_id("workspace-member", workspace_id, user_id),
                    workspace_id=workspace_id,
                    user_id=user_id,
                    role_id=role.id,
                )
                session.add(member)
            else:
                member.role_id = role.id
                member.status = "active"
            session.flush()
            return member

    def issue_token(self, user_id: str, name: str, *, expires_in_hours: int | None = None) -> str:
        raw = "awp_" + secrets.token_urlsafe(32)
        now = utcnow()
        expires_at = None
        if expires_in_hours is not None:
            if expires_in_hours <= 0:
                raise ValueError("expires_in_hours must be positive")
            expires_at = now + timedelta(hours=expires_in_hours)
        with self.database.session() as session:
            if session.get(UserModel, user_id) is None:
                raise KeyError(user_id)
            token = ApiTokenModel(
                id=stable_id("api-token", raw),
                user_id=user_id,
                name=name.strip() or "local-token",
                token_prefix=raw[:12],
                token_hash=self._hash_token(raw),
                expires_at=expires_at,
            )
            session.add(token)
            session.flush()
        return raw

    def revoke_token(self, raw_token: str) -> bool:
        with self.database.session() as session:
            token = session.execute(
                select(ApiTokenModel).where(ApiTokenModel.token_hash == self._hash_token(raw_token))
            ).scalar_one_or_none()
            if token is None or token.revoked_at is not None:
                return False
            token.revoked_at = utcnow()
            return True

    def authenticate(self, raw_token: str) -> Principal | None:
        if not raw_token or not raw_token.startswith("awp_"):
            return None
        now = utcnow()
        with self.database.session() as session:
            token = session.execute(
                select(ApiTokenModel).where(ApiTokenModel.token_hash == self._hash_token(raw_token))
            ).scalar_one_or_none()
            if token is None or token.revoked_at is not None:
                return None
            expires_at = token.expires_at
            if expires_at is not None:
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if expires_at <= now:
                    return None
            user = session.get(UserModel, token.user_id)
            if user is None or user.status != "active":
                return None
            token.last_used_at = now
            return Principal(user.id, user.email, user.display_name, token.id)

    def authorize(self, principal: Principal, workspace_id: str, permission: str) -> None:
        if permission not in PERMISSIONS:
            raise ValueError(f"unknown permission: {permission}")
        allowed = False
        with self.database.session() as session:
            membership = session.execute(
                select(WorkspaceMemberModel, RoleModel)
                .join(RoleModel, RoleModel.id == WorkspaceMemberModel.role_id)
                .where(
                    WorkspaceMemberModel.workspace_id == workspace_id,
                    WorkspaceMemberModel.user_id == principal.user_id,
                    WorkspaceMemberModel.status == "active",
                )
            ).first()
            if membership is not None:
                _, role = membership
                permission_row = session.execute(
                    select(PermissionModel).where(PermissionModel.name == permission)
                ).scalar_one()
                allowed = (
                    session.execute(
                        select(RolePermissionModel).where(
                            RolePermissionModel.role_id == role.id,
                            RolePermissionModel.permission_id == permission_row.id,
                        )
                    ).scalar_one_or_none()
                    is not None
                )
        if not allowed:
            not_found = membership is None
            self.audit(
                principal,
                permission,
                "workspace",
                workspace_id,
                {"permission": permission},
                outcome="denied",
                workspace_id=workspace_id,
            )
            raise AuthorizationDenied(not_found=not_found)
        self.audit(
            principal,
            permission,
            "workspace",
            workspace_id,
            {"permission": permission},
            workspace_id=workspace_id,
        )

    def has_any_permission(self, principal: Principal, permission: str) -> bool:
        with self.database.session() as session:
            permission_row = session.execute(
                select(PermissionModel).where(PermissionModel.name == permission)
            ).scalar_one()
            return (
                session.execute(
                    select(RolePermissionModel)
                    .join(RoleModel, RoleModel.id == RolePermissionModel.role_id)
                    .join(
                        WorkspaceMemberModel,
                        WorkspaceMemberModel.role_id == RolePermissionModel.role_id,
                    )
                    .where(
                        WorkspaceMemberModel.user_id == principal.user_id,
                        WorkspaceMemberModel.status == "active",
                        RolePermissionModel.permission_id == permission_row.id,
                    )
                ).first()
                is not None
            )

    def workspace_for(self, resource_type: str, resource_id: str) -> str | None:
        with self.database.session() as session:
            if resource_type == "workspace":
                return resource_id if session.get(WorkspaceModel, resource_id) else None
            if resource_type == "project":
                project = session.get(ProjectModel, resource_id)
                return project.workspace_id if project else None
            if resource_type == "run":
                run = session.get(RunModel, resource_id)
                if run is None:
                    return None
                project = session.get(ProjectModel, run.project_id)
                return project.workspace_id if project else None
            if resource_type == "script_version":
                script = session.get(ScriptVersionModel, resource_id)
                if script is None:
                    return None
                project = session.get(ProjectModel, script.project_id)
                return project.workspace_id if project else None
            if resource_type == "preview":
                preview = session.get(ImportPreviewModel, resource_id)
                return self._project_workspace(session, preview.project_id) if preview else None
            if resource_type == "review":
                review = session.get(ReviewTaskModel, resource_id)
                if review is None:
                    return None
                run = session.get(RunModel, review.run_id)
                return self._project_workspace(session, run.project_id) if run else None
            if resource_type == "artifact":
                artifact = session.get(ArtifactModel, resource_id)
                if artifact is None or artifact.run_id is None:
                    return None
                run = session.get(RunModel, artifact.run_id)
                return self._project_workspace(session, run.project_id) if run else None
            return None

    @staticmethod
    def _project_workspace(session: Any, project_id: str) -> str | None:
        project = session.get(ProjectModel, project_id)
        return project.workspace_id if project else None

    def accessible_project_ids(self, principal: Principal, permission: str) -> set[str]:
        with self.database.session() as session:
            rows = session.execute(
                select(ProjectModel.id, WorkspaceMemberModel.workspace_id)
                .join(
                    WorkspaceMemberModel,
                    WorkspaceMemberModel.workspace_id == ProjectModel.workspace_id,
                )
                .join(
                    RolePermissionModel,
                    RolePermissionModel.role_id == WorkspaceMemberModel.role_id,
                )
                .join(PermissionModel, PermissionModel.id == RolePermissionModel.permission_id)
                .where(
                    WorkspaceMemberModel.user_id == principal.user_id,
                    WorkspaceMemberModel.status == "active",
                    PermissionModel.name == permission,
                )
            )
            return {row[0] for row in rows}

    def put_secret(
        self, principal: Principal, workspace_id: str, name: str, value: str
    ) -> SecretRecordModel:
        self.authorize(principal, workspace_id, "secret.manage")
        codec = self._codec()
        if not name.strip() or not value:
            raise ValueError("secret name and value are required")
        with self.database.session() as session:
            record = session.execute(
                select(SecretRecordModel).where(
                    SecretRecordModel.workspace_id == workspace_id,
                    SecretRecordModel.name == name,
                )
            ).scalar_one_or_none()
            if record is not None:
                record.ciphertext = codec.encrypt(value)
                record.version += 1
                record.key_version = codec.key_version
            else:
                record = SecretRecordModel(
                    id=stable_id("secret", workspace_id, name),
                    workspace_id=workspace_id,
                    name=name,
                    ciphertext=codec.encrypt(value),
                    key_version=codec.key_version,
                    version=1,
                    created_by=principal.user_id,
                )
                session.add(record)
            session.flush()
            return record

    def rotate_secret(
        self, principal: Principal, workspace_id: str, name: str, value: str
    ) -> SecretRecordModel:
        self.authorize(principal, workspace_id, "secret.manage")
        with self.database.session() as session:
            existing = session.execute(
                select(SecretRecordModel).where(
                    SecretRecordModel.workspace_id == workspace_id,
                    SecretRecordModel.name == name,
                )
            ).scalar_one_or_none()
            if existing is None:
                raise KeyError(name)
        return self.put_secret(principal, workspace_id, name, value)

    def get_secret(self, principal: Principal, workspace_id: str, name: str) -> str:
        self.authorize(principal, workspace_id, "secret.read")
        with self.database.session() as session:
            record = session.execute(
                select(SecretRecordModel).where(
                    SecretRecordModel.workspace_id == workspace_id,
                    SecretRecordModel.name == name,
                )
            ).scalar_one_or_none()
            if record is None:
                raise KeyError(name)
            return self._codec().decrypt(record.ciphertext)

    def list_secret_metadata(self, principal: Principal, workspace_id: str) -> list[dict[str, Any]]:
        self.authorize(principal, workspace_id, "secret.read")
        with self.database.session() as session:
            records = session.execute(
                select(SecretRecordModel)
                .where(SecretRecordModel.workspace_id == workspace_id)
                .order_by(SecretRecordModel.name)
            ).scalars()
            return [
                {"name": item.name, "version": item.version, "key_version": item.key_version}
                for item in records
            ]

    def audit(
        self,
        principal: Principal | None,
        action: str,
        resource_type: str,
        resource_id: str,
        payload: dict[str, Any] | None = None,
        *,
        outcome: str = "success",
        workspace_id: str | None = None,
    ) -> AuditEventModel:
        safe_payload = self._redact(payload or {})
        actor_id = principal.user_id if principal else "system"
        actor_type = "user" if principal else "system"
        with self.database.session() as session:
            latest = session.execute(
                select(AuditEventModel).order_by(desc(AuditEventModel.sequence)).limit(1)
            ).scalar_one_or_none()
            sequence = (latest.sequence + 1) if latest else 1
            previous_hash = latest.event_hash if latest else "0" * 64
            material = {
                "sequence": sequence,
                "workspace_id": workspace_id,
                "actor_id": actor_id,
                "actor_type": actor_type,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "outcome": outcome,
                "payload": safe_payload,
                "previous_hash": previous_hash,
            }
            event = AuditEventModel(
                id=stable_id("audit", sequence, action, resource_type, resource_id),
                sequence=sequence,
                workspace_id=workspace_id,
                actor_id=actor_id,
                actor_type=actor_type,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                outcome=outcome,
                payload_json=safe_payload,
                previous_hash=previous_hash,
                event_hash=content_hash(material),
            )
            session.add(event)
            session.flush()
            return event

    def verify_audit_chain(self) -> bool:
        with self.database.session() as session:
            events = list(
                session.execute(
                    select(AuditEventModel).order_by(AuditEventModel.sequence)
                ).scalars()
            )
        previous = "0" * 64
        for event in events:
            material = {
                "sequence": event.sequence,
                "workspace_id": event.workspace_id,
                "actor_id": event.actor_id,
                "actor_type": event.actor_type,
                "action": event.action,
                "resource_type": event.resource_type,
                "resource_id": event.resource_id,
                "outcome": event.outcome,
                "payload": event.payload_json,
                "previous_hash": previous,
            }
            if event.previous_hash != previous or event.event_hash != content_hash(material):
                return False
            previous = event.event_hash
        return True

    def list_audit_events(
        self, principal: Principal, *, workspace_id: str | None = None
    ) -> list[dict[str, Any]]:
        if workspace_id is not None:
            self.authorize(principal, workspace_id, "audit.read")
        elif not self.has_any_permission(principal, "audit.read"):
            raise AuthorizationDenied()
        with self.database.session() as session:
            statement = select(AuditEventModel).order_by(AuditEventModel.sequence)
            if workspace_id is not None:
                statement = statement.where(AuditEventModel.workspace_id == workspace_id)
            events = session.execute(statement).scalars()
            return [self._serialize_audit(event) for event in events]

    @staticmethod
    def _hash_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @staticmethod
    def _serialize_audit(event: AuditEventModel) -> dict[str, Any]:
        return {
            "id": event.id,
            "sequence": event.sequence,
            "workspace_id": event.workspace_id,
            "actor_id": event.actor_id,
            "actor_type": event.actor_type,
            "action": event.action,
            "resource_type": event.resource_type,
            "resource_id": event.resource_id,
            "outcome": event.outcome,
            "payload_json": event.payload_json,
            "previous_hash": event.previous_hash,
            "event_hash": event.event_hash,
            "created_at": event.created_at.isoformat() if event.created_at else None,
        }

    def _codec(self) -> _LocalSecretCodec:
        return _LocalSecretCodec(self.settings.secret_master_key)

    @staticmethod
    def _redact(payload: dict[str, Any]) -> dict[str, Any]:
        blocked = ("token", "secret", "password", "key", "ciphertext", "authorization")
        result: dict[str, Any] = {}
        for key, value in payload.items():
            if any(part in key.lower() for part in blocked):
                result[key] = "[REDACTED]"
            elif isinstance(value, dict):
                result[key] = SecurityService._redact(value)
            else:
                result[key] = value
        return json.loads(json.dumps(result, ensure_ascii=False, default=str))
