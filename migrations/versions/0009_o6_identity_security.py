"""Add O6 identity, RBAC, secrets and tamper-evident audit tables."""

from alembic import op
from sqlalchemy import inspect

from agent_platform.db import (
    ApiTokenModel,
    AuditEventModel,
    PermissionModel,
    RoleModel,
    RolePermissionModel,
    SecretRecordModel,
    UserModel,
    WorkspaceMemberModel,
)

revision = "0009_o6_identity_security"
down_revision = "0008_o5_task_leases"
branch_labels = None
depends_on = None


_MODELS = (
    UserModel,
    RoleModel,
    PermissionModel,
    RolePermissionModel,
    WorkspaceMemberModel,
    ApiTokenModel,
    SecretRecordModel,
    AuditEventModel,
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    for model in _MODELS:
        if not inspector.has_table(model.__tablename__):
            model.__table__.create(bind=bind)
            inspector = inspect(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    for model in reversed(_MODELS):
        if inspector.has_table(model.__tablename__):
            model.__table__.drop(bind=bind)
            inspector = inspect(bind)
