"""add full text search to chunks

Revision ID: d1a7c3e9b201
Revises: 823e5c1eaafc
Create Date: 2026-12-18 10:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d1a7c3e9b201"
down_revision: str | Sequence[str] | None = "823e5c1eaafc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A generated column: Postgres keeps it in sync with `text` by itself.
    op.execute(
        "ALTER TABLE document_chunks ADD COLUMN search_vector tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', text)) STORED"
    )
    op.execute(
        "CREATE INDEX document_chunks_search_vector_idx "
        "ON document_chunks USING gin (search_vector)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS document_chunks_search_vector_idx")
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS search_vector")
