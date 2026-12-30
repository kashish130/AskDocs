"""Check the database itself: RLS is on and askdocs_app has the grants it needs.

These read Postgres' catalog on the migrated RLS test database, so they test the real
migrations, not the SQLAlchemy models.
"""

from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from tests.conftest import RLS_TEST_DB

pytestmark = pytest.mark.anyio

# Tables that hold organization_id but are deliberately NOT under RLS:
# memberships is read before we know the org (to check that you belong to it).
RLS_EXEMPT = {"memberships"}


@pytest.fixture
async def admin_conn(rls_client: AsyncClient) -> AsyncIterator[AsyncConnection]:
    # rls_client has already created and migrated the RLS test database.
    url = make_url(settings.database_url).set(database=RLS_TEST_DB)
    engine = create_async_engine(url, poolclass=NullPool)
    async with engine.connect() as conn:
        yield conn
    await engine.dispose()


async def _tenant_tables(conn: AsyncConnection) -> list[str]:
    rows = await conn.execute(
        text(
            "SELECT table_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name = 'organization_id' "
            "ORDER BY table_name"
        )
    )
    return [r[0] for r in rows if r[0] not in RLS_EXEMPT]


async def test_tenant_tables_include_documents_and_chunks(admin_conn: AsyncConnection) -> None:
    tables = await _tenant_tables(admin_conn)

    assert {"documents", "document_chunks"} <= set(tables)


async def test_every_tenant_table_has_forced_rls_and_a_policy(
    admin_conn: AsyncConnection,
) -> None:
    for table in await _tenant_tables(admin_conn):
        row = (
            await admin_conn.execute(
                text(
                    "SELECT c.relrowsecurity, c.relforcerowsecurity, "
                    "  (SELECT count(*) FROM pg_policies p WHERE p.tablename = c.relname) "
                    "FROM pg_class c WHERE c.relname = :t AND c.relkind = 'r'"
                ),
                {"t": table},
            )
        ).one()
        enabled, forced, policies = row
        assert enabled, f"RLS is not enabled on {table}"
        assert forced, f"RLS is not FORCED on {table}"
        assert policies >= 1, f"{table} has no RLS policy"


async def test_app_role_has_crud_grants_on_every_table(admin_conn: AsyncConnection) -> None:
    rows = await admin_conn.execute(
        text(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
            "AND tablename <> 'alembic_version'"
        )
    )
    for (table,) in rows.all():
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            allowed = (
                await admin_conn.execute(
                    text("SELECT has_table_privilege('askdocs_app', :t, :p)"),
                    {"t": f"public.{table}", "p": privilege},
                )
            ).scalar()
            assert allowed, f"askdocs_app lacks {privilege} on {table}"


async def test_app_role_is_not_superuser_and_cannot_bypass_rls(
    admin_conn: AsyncConnection,
) -> None:
    superuser, bypass = (
        await admin_conn.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'askdocs_app'")
        )
    ).one()

    assert superuser is False
    assert bypass is False
