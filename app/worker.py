"""Background worker: processes uploaded documents (INGEST_MODE=queue).

Run it next to the API:   uv run python -m app.worker

The loop, like a kitchen ticket rail:
1. claim the oldest waiting document (claim_document_job: one worker per document,
   thanks to FOR UPDATE SKIP LOCKED);
2. process it as askdocs_app with app.current_org set to the document's organization;
3. on an unexpected error, put it back in the queue with exponential back-off
   (10s, 20s, 40s, ...) until ingest_max_attempts, then mark it "failed".
"""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.db import SessionLocal, set_current_org
from app.ingest import ingest_document
from app.models import Document
from app.storage import Storage, get_storage

logger = logging.getLogger("askdocs.worker")


def retry_delay(attempts: int) -> timedelta:
    """Exponential back-off: base, 2*base, 4*base, ... after attempt 1, 2, 3, ..."""
    return timedelta(seconds=settings.ingest_retry_base_seconds * 2 ** max(attempts - 1, 0))


async def claim_next_job(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[uuid.UUID, uuid.UUID] | None:
    async with session_factory() as db:
        row = (
            await db.execute(
                text("SELECT document_id, organization_id FROM claim_document_job(:lease)"),
                {"lease": settings.ingest_lease_seconds},
            )
        ).first()
        await db.commit()
    if row is None:
        return None
    return row.document_id, row.organization_id


async def _load(db: AsyncSession, document_id: uuid.UUID, org_id: uuid.UUID) -> Document | None:
    return await db.scalar(
        select(Document).where(Document.id == document_id, Document.organization_id == org_id)
    )


async def process_job(
    session_factory: async_sessionmaker[AsyncSession],
    storage: Storage,
    document_id: uuid.UUID,
    org_id: uuid.UUID,
) -> str:
    """Process one claimed document; returns its new status."""
    async with session_factory() as db:
        await set_current_org(db, org_id)
        document = await _load(db, document_id, org_id)
        if document is None:  # deleted after it was claimed
            return "missing"
        try:
            data = await storage.get(document.storage_key)
            await ingest_document(db, document, data)
            await db.commit()
            logger.info("document %s: %s", document_id, document.status)
            return document.status
        except Exception as e:
            logger.exception("document %s: processing failed", document_id)
            error_name = type(e).__name__

        # The failed transaction is gone (and SET LOCAL with it): start a fresh one.
        await db.rollback()
        await set_current_org(db, org_id)
        document = await _load(db, document_id, org_id)
        if document is None:
            return "missing"
        attempt_info = f"attempt {document.attempts} of {settings.ingest_max_attempts}"
        document.locked_until = None
        if document.attempts >= settings.ingest_max_attempts:
            document.status = "failed"
            document.error = f"Processing failed ({error_name}); gave up after {attempt_info}"
        else:
            document.status = "queued"
            document.next_attempt_at = datetime.now(UTC) + retry_delay(document.attempts)
            document.error = f"Processing failed ({error_name}) on {attempt_info}; will retry"
        await db.commit()
        return document.status


async def run_once(session_factory: async_sessionmaker[AsyncSession], storage: Storage) -> bool:
    """Process at most one job. Returns False when the queue was empty."""
    job = await claim_next_job(session_factory)
    if job is None:
        return False
    await process_job(session_factory, storage, *job)
    return True


async def run_forever(
    session_factory: async_sessionmaker[AsyncSession],
    storage: Storage,
    stop: asyncio.Event | None = None,
) -> None:
    stop = stop or asyncio.Event()
    logger.info("worker started (poll every %ss)", settings.worker_poll_seconds)
    while not stop.is_set():
        try:
            worked = await run_once(session_factory, storage)
        except Exception:
            # e.g. the database restarted: wait, then keep going.
            logger.exception("worker loop error")
            worked = False
        if not worked:
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.worker_poll_seconds)
            except TimeoutError:
                pass


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        asyncio.run(run_forever(SessionLocal, get_storage()))
    except KeyboardInterrupt:
        logger.info("worker stopped")


if __name__ == "__main__":
    main()
