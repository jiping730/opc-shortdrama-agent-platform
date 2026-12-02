"""Add the transactional outbox used by the production worker boundary."""

from alembic import op

from agent_platform.db import OutboxEventModel

revision = "0007_o5_outbox"
down_revision = "0006_external_call_recon"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    OutboxEventModel.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    OutboxEventModel.__table__.drop(bind=bind, checkfirst=True)
