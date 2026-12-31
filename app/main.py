import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ask import router as ask_router
from app.auth import router as auth_router
from app.config import settings
from app.conversations import router as conversations_router
from app.db import get_db
from app.documents import router as documents_router
from app.embeddings import EmbeddingUnavailableError
from app.llm import LLMUnavailableError
from app.orgs import router as orgs_router
from app.usage import router as usage_router

logger = logging.getLogger("askdocs")

app = FastAPI(
    title="AskDocs",
    description="Multi-tenant document Q&A: answers only from your organization's documents.",
    version="1.0.0",
)

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )


@app.middleware("http")
async def request_id_and_security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Give every request an id (for logs and support) and add safe default headers."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("unhandled error (request %s)", request_id)
        response = JSONResponse(
            {"detail": "Internal server error", "request_id": request_id},
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _unavailable(detail: str) -> JSONResponse:
    return JSONResponse(
        {"detail": detail},
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        headers={"Retry-After": "10"},
    )


@app.exception_handler(LLMUnavailableError)
async def llm_unavailable(request: Request, exc: LLMUnavailableError) -> JSONResponse:
    logger.warning("LLM unavailable: %s", exc)
    return _unavailable("The answer service is temporarily unavailable, please try again")


@app.exception_handler(EmbeddingUnavailableError)
async def embedding_unavailable(request: Request, exc: EmbeddingUnavailableError) -> JSONResponse:
    logger.warning("Embedding service unavailable: %s", exc)
    return _unavailable("The search service is temporarily unavailable, please try again")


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
