import uuid
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, StringConstraints

from app.llm import Source, get_llm
from app.permissions import OrgMember, TenantDb
from app.rag import search_chunks

router = APIRouter(prefix="/orgs/{org_id}/ask", tags=["ask"])


class AskRequest(BaseModel):
    question: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
    ]
    k: int = Field(default=5, ge=1, le=20)


class SourceOut(BaseModel):
    document_id: uuid.UUID
    document_filename: str
    chunk_index: int
    text: str


class AskResponse(BaseModel):
    answer: str
    sources: list[SourceOut]


@router.post("", response_model=AskResponse, status_code=status.HTTP_200_OK)
async def ask(
    body: AskRequest,
    ctx: OrgMember,
    db: TenantDb,
) -> AskResponse:
    retrieved = await search_chunks(db, ctx.org.id, body.question, k=body.k)
    llm_sources = [
        Source(n=i, filename=r.document_filename, text=r.chunk_text)
        for i, r in enumerate(retrieved, start=1)
    ]
    result = await get_llm().answer(body.question, llm_sources, history=[])
    answer = result.text
    sources = [
        SourceOut(
            document_id=r.document_id,
            document_filename=r.document_filename,
            chunk_index=r.chunk_index,
            text=r.chunk_text,
        )
        for r in retrieved
    ]
    return AskResponse(answer=answer, sources=sources)
