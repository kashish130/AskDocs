import uuid
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, StringConstraints

from app.permissions import OrgMember, TenantDb
from app.rag import RagAnswer, answer_question
from app.usage import enforce_question_limits, record_question

router = APIRouter(prefix="/orgs/{org_id}/ask", tags=["ask"])

Question = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
]


class AskRequest(BaseModel):
    question: Question
    k: int = Field(default=5, ge=1, le=20)


class CitationOut(BaseModel):
    n: int = Field(description="The [n] marker used in the answer")
    document_id: uuid.UUID
    document_filename: str
    chunk_index: int
    text: str


class AskResponse(BaseModel):
    answer: str
    found: bool = Field(description="False when the documents do not contain the answer")
    citations: list[CitationOut]


def to_response(result: RagAnswer) -> AskResponse:
    return AskResponse(
        answer=result.answer,
        found=result.found,
        citations=[
            CitationOut(
                n=c.n,
                document_id=c.document_id,
                document_filename=c.document_filename,
                chunk_index=c.chunk_index,
                text=c.text,
            )
            for c in result.citations
        ],
    )


@router.post("", response_model=AskResponse, status_code=status.HTTP_200_OK)
async def ask(body: AskRequest, ctx: OrgMember, db: TenantDb) -> AskResponse:
    await enforce_question_limits(db, ctx)
    result = await answer_question(db, ctx.org.id, body.question, k=body.k)
    record_question(db, ctx, result)
    await db.commit()
    return to_response(result)
