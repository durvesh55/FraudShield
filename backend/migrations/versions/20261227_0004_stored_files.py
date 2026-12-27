"""Files kept in the database, for hosts without a lasting disk

Revision ID: 0004
Revises: 0003
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "stored_files",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("signature", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stored_files")),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE",
                                name=op.f("fk_stored_files_organization_id_organizations")),
        sa.UniqueConstraint("path", name=op.f("uq_stored_files_path")),
    )
    op.create_index(op.f("ix_stored_files_organization_id"), "stored_files", ["organization_id"])
    op.execute("ALTER TABLE stored_files ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE stored_files FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON stored_files "
               f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})")
    op.execute("GRANT SELECT, INSERT ON stored_files TO fraudshield_app")


def downgrade() -> None:
    op.drop_table("stored_files")
