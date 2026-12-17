import uuid
from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.app_database_url, echo=settings.sql_echo)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def set_current_org(db: AsyncSession, org_id: uuid.UUID) -> None:
    """Tell Postgres RLS which organization this transaction works for.

    `set_config(..., true)` is the same as SET LOCAL: it lasts until the transaction
    ends (commit or rollback), so call it again after either.
    """
    await db.execute(
        text("SELECT set_config('app.current_org', :org_id, true)"),
        {"org_id": str(org_id)},
    )
