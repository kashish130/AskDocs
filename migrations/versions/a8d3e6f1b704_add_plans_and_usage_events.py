"""add plans and usage events

Revision ID: a8d3e6f1b704
Revises: f7c9d2b4e503
Create Date: 2026-12-18 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a8d3e6f1b704"
down_revision: str | Sequence[str] | None = "f7c9d2b4e503"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("plan", sa.String(length=20), server_default="free", nullable=False),
    )
    op.create_check_constraint(
        "ck_organization_plan", "organizations", "plan IN ('free', 'pro', 'enterprise')"
    )

    op.create_table(
        "usage_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completion_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("kind IN ('question', 'upload')", name="ck_usage_kind"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    # Serves both "this org this month" and "this user in the last minute" counts.
    op.create_index(
        "ix_usage_events_org_kind_created",
        "usage_events",
        ["organization_id", "kind", "created_at"],
    )

    op.execute("ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE usage_events FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation_policy ON usage_events
        USING (organization_id::text = current_setting('app.current_org', TRUE))
        WITH CHECK (organization_id::text = current_setting('app.current_org', TRUE))
        """
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON usage_events TO askdocs_app")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON usage_events")
    op.drop_index("ix_usage_events_org_kind_created", table_name="usage_events")
    op.drop_table("usage_events")
    op.drop_constraint("ck_organization_plan", "organizations", type_="check")
    op.drop_column("organizations", "plan")
