from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ask import router as ask_router
from app.auth import router as auth_router
from app.conversations import router as conversations_router
from app.db import get_db
from app.documents import router as documents_router
from app.orgs import router as orgs_router
from app.usage import router as usage_router

app = FastAPI()


@app.get("/health")
async def health(db: Annotated[AsyncSession, Depends(get_db)]) -> dict[str, str]:
    await db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "up"}


app.include_router(auth_router)
app.include_router(orgs_router)
app.include_router(documents_router)
app.include_router(ask_router)
app.include_router(conversations_router)
app.include_router(usage_router)
