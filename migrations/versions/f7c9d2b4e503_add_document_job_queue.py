"""add document job queue

Revision ID: f7c9d2b4e503
Revises: e4b2f8a1c302
Create Date: 2026-12-18 12:00:00.000000

The documents table doubles as the job queue for the background worker:
- attempts:        how many times processing has been tried
- next_attempt_at: when a queued document may be (re)tried (for retry back-off)
- locked_until:    a lease; if a worker dies mid-job, the job is picked up again after it

claim_document_job() is SECURITY DEFINER: it runs with the rights of its owner (the
migration role), so the worker, connected as the restricted askdocs_app role, can claim
the next job of ANY organization without being able to read other rows. It returns only
ids; the worker then processes the document as askdocs_app with app.current_org set.
Note: SECURITY DEFINER skips RLS only if the owner is a superuser or has BYPASSRLS
(FORCE ROW LEVEL SECURITY applies to plain table owners). The docker/CI role is a superuser.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f7c9d2b4e503"
down_revision: str | Sequence[str] | None = "e4b2f8a1c302"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "documents", sa.Column("attempts", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "documents",
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.add_column("documents", sa.Column("locked_until", sa.DateTime(timezone=True)))
    op.execute(
        "CREATE INDEX documents_pending_jobs_idx ON documents (next_attempt_at) "
        "WHERE status IN ('queued', 'processing')"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION claim_document_job(lease_seconds integer)
        RETURNS TABLE (document_id uuid, organization_id uuid)
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            UPDATE documents AS d
            SET status = 'processing',
                attempts = d.attempts + 1,
                locked_until = now() + make_interval(secs => lease_seconds)
            WHERE d.id = (
                SELECT j.id FROM documents AS j
                WHERE (j.status = 'queued' AND j.next_attempt_at <= now())
                   OR (j.status = 'processing' AND j.locked_until < now())
                ORDER BY j.next_attempt_at
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            )
            RETURNING d.id, d.organization_id;
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION claim_document_job(integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION claim_document_job(integer) TO askdocs_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS claim_document_job(integer)")
    op.execute("DROP INDEX IF EXISTS documents_pending_jobs_idx")
    op.drop_column("documents", "locked_until")
    op.drop_column("documents", "next_attempt_at")
    op.drop_column("documents", "attempts")
