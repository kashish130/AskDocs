import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.embeddings import embed_texts
from app.models import Document, DocumentChunk


@dataclass
class RetrievalChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_filename: str
    chunk_index: int
    chunk_text: str
    distance: float


async def search_chunks(
    db: AsyncSession,
    org_id: uuid.UUID,
    question: str,
    k: int = 5,
) -> list[RetrievalChunk]:
    """Search one organization's chunks for the ones closest to the question.

    The explicit organization_id filter is defence in depth: RLS would also hide
    other organizations' rows, but this query must be safe even without RLS.
    """
    # Embed the question
    if not question:
        return []
    [query_vector] = await embed_texts([question])
    distance = DocumentChunk.embedding.cosine_distance(query_vector)
    result = await db.execute(
        select(
            DocumentChunk.id.label("chunk_id"),
            DocumentChunk.document_id.label("document_id"),
            Document.filename.label("document_filename"),
            DocumentChunk.chunk_index.label("chunk_index"),
            DocumentChunk.text.label("chunk_text"),
            distance.label("distance"),
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == org_id,
            Document.organization_id == org_id,
            DocumentChunk.embedding.is_not(None),
        )
        .order_by(distance)
        .limit(k)
    )
    return [
        RetrievalChunk(
            chunk_id=row.chunk_id,
            document_id=row.document_id,
            document_filename=row.document_filename,
            chunk_index=row.chunk_index,
            chunk_text=row.chunk_text,
            distance=row.distance,
        )
        for row in result
    ]
