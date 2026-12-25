"""two-factor sign-in, and organization registration by the runtime role

Revision ID: 0002
Revises: 0001
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("mfa_secret", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("mfa_enabled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("mfa_last_step", sa.BigInteger(), nullable=True))
    op.add_column("users", sa.Column("mfa_recovery_hashes", postgresql.JSONB(), nullable=False,
                                     server_default=sa.text("'[]'::jsonb")))
    # The org_insert policy still limits a new row to the id bound to the transaction.
    op.execute("GRANT INSERT ON organizations TO fraudshield_app")


def downgrade() -> None:
    op.execute("REVOKE INSERT ON organizations FROM fraudshield_app")
    for column in ("mfa_recovery_hashes", "mfa_last_step", "mfa_enabled_at", "mfa_secret"):
        op.drop_column("users", column)
