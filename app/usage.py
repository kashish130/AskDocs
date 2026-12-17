"""Plans, quotas, rate limits and usage tracking.

Every question and upload is recorded as a usage_event. Those rows are used to:
- rate-limit:  each user may ask N questions per minute per organization (429);
- enforce quotas: questions per month and documents per organization (402);
- report usage (GET /orgs/{org_id}/usage), e.g. as the basis for an invoice.

The limits are "soft": two requests at the very same moment can both pass the check.
That is fine for quotas; a hard guarantee would need a lock or a counter row.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, UsageEvent
from app.permissions import OrgContext, OrgMember, TenantDb
from app.rag import RagAnswer

RATE_WINDOW = timedelta(minutes=1)


@dataclass(frozen=True)
class Plan:
    name: str
    max_documents: int
    questions_per_month: int
    questions_per_minute: int  # per user


PLANS: dict[str, Plan] = {
    "free": Plan("free", max_documents=20, questions_per_month=300, questions_per_minute=10),
    "pro": Plan("pro", max_documents=1_000, questions_per_month=10_000, questions_per_minute=60),
    "enterprise": Plan(
        "enterprise", max_documents=100_000, questions_per_month=1_000_000, questions_per_minute=300
    ),
}


def plan_for(ctx: OrgContext) -> Plan:
    return PLANS.get(ctx.org.plan, PLANS["free"])


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def _count_questions(
    db: AsyncSession, ctx: OrgContext, since: datetime, only_me: bool = False
) -> int:
    query = select(func.count()).where(
        UsageEvent.organization_id == ctx.org.id,
        UsageEvent.kind == "question",
        UsageEvent.created_at >= since,
    )
    if only_me:
        query = query.where(UsageEvent.user_id == ctx.user.id)
    return int(await db.scalar(query) or 0)


async def _count_documents(db: AsyncSession, ctx: OrgContext) -> int:
    query = select(func.count()).where(Document.organization_id == ctx.org.id)
    return int(await db.scalar(query) or 0)


async def enforce_question_limits(db: AsyncSession, ctx: OrgContext) -> None:
    plan = plan_for(ctx)
    now = datetime.now(UTC)
    recent = await _count_questions(db, ctx, now - RATE_WINDOW, only_me=True)
    if recent >= plan.questions_per_minute:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many questions: the limit is {plan.questions_per_minute} per minute",
            headers={"Retry-After": str(int(RATE_WINDOW.total_seconds()))},
        )
    if await _count_questions(db, ctx, month_start(now)) >= plan.questions_per_month:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            f"Monthly question quota of the {plan.name} plan "
            f"({plan.questions_per_month}) is used up",
        )


async def enforce_document_limit(db: AsyncSession, ctx: OrgContext) -> None:
    plan = plan_for(ctx)
    if await _count_documents(db, ctx) >= plan.max_documents:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            f"The {plan.name} plan allows {plan.max_documents} documents",
        )


def record_question(db: AsyncSession, ctx: OrgContext, result: RagAnswer) -> None:
    db.add(
        UsageEvent(
            organization_id=ctx.org.id,
            user_id=ctx.user.id,
            kind="question",
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
        )
    )


def record_upload(db: AsyncSession, ctx: OrgContext) -> None:
    db.add(UsageEvent(organization_id=ctx.org.id, user_id=ctx.user.id, kind="upload"))


# --- Usage report ---

router = APIRouter(prefix="/orgs/{org_id}/usage", tags=["usage"])


class UsageOut(BaseModel):
    plan: str
    period_start: datetime
    questions_used: int
    questions_limit: int
    documents_used: int
    documents_limit: int
    prompt_tokens: int
    completion_tokens: int


@router.get("", response_model=UsageOut)
async def get_usage(ctx: OrgMember, db: TenantDb) -> UsageOut:
    plan = plan_for(ctx)
    start = month_start()
    tokens = (
        await db.execute(
            select(
                func.coalesce(func.sum(UsageEvent.prompt_tokens), 0),
                func.coalesce(func.sum(UsageEvent.completion_tokens), 0),
            ).where(UsageEvent.organization_id == ctx.org.id, UsageEvent.created_at >= start)
        )
    ).one()
    return UsageOut(
        plan=plan.name,
        period_start=start,
        questions_used=await _count_questions(db, ctx, start),
        questions_limit=plan.questions_per_month,
        documents_used=await _count_documents(db, ctx),
        documents_limit=plan.max_documents,
        prompt_tokens=int(tokens[0]),
        completion_tokens=int(tokens[1]),
    )
