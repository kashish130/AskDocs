"""Turn an uploaded file into searchable chunks: extract -> chunk -> embed -> store.

Used in two places:
- the upload request itself, when INGEST_MODE=inline;
- the background worker (app/worker.py), when INGEST_MODE=queue.
"""

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.chunking import chunk_text
from app.embeddings import embed_texts
from app.extraction import ExtractionError, extract_text
from app.models import Document, DocumentChunk

NO_TEXT_ERROR = "No text could be extracted from this file (is it a scanned image?)"


async def ingest_document(db: AsyncSession, document: Document, data: bytes) -> None:
    """Process one document inside the caller's transaction; the caller commits.

    Bad files (unreadable, no text) are a PERMANENT failure: status becomes "failed"
    and nothing is raised, since retrying cannot help. Anything else that goes wrong
    (e.g. the embedding model) raises, so the worker can retry it later.
    """
    try:
        text = extract_text(data, document.content_type)
        chunk_texts = chunk_text(text)
    except (ExtractionError, ValueError) as e:
        document.status = "failed"
        document.error = str(e)[:500]
        return
    if not chunk_texts:
        document.status = "failed"
        document.error = NO_TEXT_ERROR
        return

    embeddings = await embed_texts(chunk_texts)

    # A retry must not duplicate chunks of an earlier attempt.
    await db.execute(
        delete(DocumentChunk).where(
            DocumentChunk.document_id == document.id,
            DocumentChunk.organization_id == document.organization_id,
        )
    )
    for idx, (content, vector) in enumerate(zip(chunk_texts, embeddings, strict=True)):
        db.add(
            DocumentChunk(
                document_id=document.id,
                organization_id=document.organization_id,
                chunk_index=idx,
                text=content,
                embedding=vector,
            )
        )
    document.status = "ready"
    document.error = None
    document.locked_until = None
