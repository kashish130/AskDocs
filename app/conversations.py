"""Saved conversations: ask follow-up questions in a thread and read it back later.

A conversation belongs to one organization AND one user: other members of the same
organization cannot read it (every query filters on both).
"""

import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ask import CitationOut, Question
from app.config import settings
from app.llm import Turn
from app.models import Conversation, Message
from app.permissions import OrgContext, OrgMember, TenantDb
from app.rag import answer_question
from app.usage import enforce_question_limits, record_question

router = APIRouter(prefix="/orgs/{org_id}/conversations", tags=["conversations"])

TITLE_LENGTH = 80


class ConversationCreate(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    found: bool | None
    citations: list[CitationOut]
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class MessageCreate(BaseModel):
    question: Question
    k: int = Field(default=5, ge=1, le=20)


class ExchangeOut(BaseModel):
    question: MessageOut
    answer: MessageOut


async def _get_own_conversation(
    db: AsyncSession, ctx: OrgContext, conversation_id: uuid.UUID
) -> Conversation:
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.org.id,
            Conversation.user_id == ctx.user.id,
        )
    )
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conversation


async def _messages(db: AsyncSession, ctx: OrgContext, conversation_id: uuid.UUID) -> list[Message]:
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.organization_id == ctx.org.id)
        .order_by(Message.created_at)
    )
    return list(result.scalars().all())


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ConversationOut)
async def create_conversation(
    body: ConversationCreate, ctx: OrgMember, db: TenantDb
) -> Conversation:
    conversation = Conversation(
        id=uuid.uuid4(), organization_id=ctx.org.id, user_id=ctx.user.id, title=body.title or None
    )
    db.add(conversation)
    await db.flush()  # eager_defaults: created_at/updated_at come back here
    await db.commit()
    return conversation


@router.get("", response_model=list[ConversationOut])
async def list_conversations(ctx: OrgMember, db: TenantDb) -> list[Conversation]:
    result = await db.execute(
        select(Conversation)
        .where(Conversation.organization_id == ctx.org.id, Conversation.user_id == ctx.user.id)
        .order_by(Conversation.updated_at.desc())
    )
    return list(result.scalars().all())


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID, ctx: OrgMember, db: TenantDb
) -> ConversationDetail:
    conversation = await _get_own_conversation(db, ctx, conversation_id)
    messages = await _messages(db, ctx, conversation.id)
    return ConversationDetail(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: uuid.UUID, ctx: OrgMember, db: TenantDb) -> Response:
    conversation = await _get_own_conversation(db, ctx, conversation_id)
    await db.execute(
        delete(Conversation).where(
            Conversation.id == conversation.id, Conversation.organization_id == ctx.org.id
        )
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{conversation_id}/messages",
    status_code=status.HTTP_201_CREATED,
    response_model=ExchangeOut,
)
async def ask_in_conversation(
    conversation_id: uuid.UUID, body: MessageCreate, ctx: OrgMember, db: TenantDb
) -> ExchangeOut:
    conversation = await _get_own_conversation(db, ctx, conversation_id)
    await enforce_question_limits(db, ctx)

    previous = await _messages(db, ctx, conversation.id)
    history = [
        Turn(role="user" if m.role == "user" else "assistant", content=m.content)
        for m in previous[-settings.history_turns :]
    ]
    # Follow-ups like "and for the Pro plan?" are short: search with the previous
    # question as well, so the retriever knows what "it" refers to.
    last_question = next((m.content for m in reversed(previous) if m.role == "user"), None)
    retrieval_query = f"{last_question}\n{body.question}" if last_question else body.question

    result = await answer_question(
        db, ctx.org.id, body.question, k=body.k, history=history, retrieval_query=retrieval_query
    )

    citations: list[dict[str, Any]] = [
        {**asdict(c), "document_id": str(c.document_id)} for c in result.citations
    ]
    question = Message(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        organization_id=ctx.org.id,
        role="user",
        content=body.question,
        citations=[],
    )
    answer = Message(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        organization_id=ctx.org.id,
        role="assistant",
        content=result.answer,
        found=result.found,
        citations=citations,
    )
    db.add(question)
    await db.flush()  # flush one by one so clock_timestamp() orders them
    db.add(answer)
    await db.flush()
    if conversation.title is None:
        conversation.title = body.question[:TITLE_LENGTH]
    conversation.updated_at = datetime.now(UTC)
    record_question(db, ctx, result)
    await db.commit()
    return ExchangeOut(
        question=MessageOut.model_validate(question), answer=MessageOut.model_validate(answer)
    )
