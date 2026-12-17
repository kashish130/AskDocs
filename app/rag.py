"""Find the chunks that best match a question: hybrid search.

Two searches run side by side, like asking two librarians:
- vector search (pgvector): finds chunks with a similar MEANING;
- keyword search (Postgres full text): finds chunks that share exact WORDS
  (names, codes, numbers that embeddings tend to blur).
Their ranked lists are merged with Reciprocal Rank Fusion (RRF): a chunk scores
1 / (60 + its rank) in each list it appears in, and the scores are added up.

Every query filters on organization_id explicitly (defence in depth, on top of RLS).
"""

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.embeddings import content_words, embed_texts
from app.llm import NOT_FOUND_ANSWER, Source, Turn, get_llm
from app.models import Document, DocumentChunk

RRF_K = 60
MAX_QUERY_WORDS = 32


@dataclass
class RetrievalChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_filename: str
    chunk_index: int
    chunk_text: str
    score: float = 0.0  # fused RRF score: higher is better
    distance: float | None = None  # cosine distance, if the vector search found it
    keyword_rank: float | None = None  # ts_rank_cd, if the keyword search found it

    @property
    def is_relevant(self) -> bool:
        """Close enough in meaning, or shares words with the question."""
        if self.keyword_rank is not None:
            return True
        return self.distance is not None and self.distance <= settings.max_vector_distance


def keyword_query(question: str) -> str | None:
    """Build an OR tsquery ("pro | plan | cost") from the question's content words.

    Only [a-z0-9] words get through, so the user cannot inject tsquery operators.
    """
    words = list(dict.fromkeys(content_words(question)))[:MAX_QUERY_WORDS]
    return " | ".join(words) or None


def _base_select(org_id: uuid.UUID, *extra: Any) -> Select[Any]:
    return (
        select(
            DocumentChunk.id.label("chunk_id"),
            DocumentChunk.document_id.label("document_id"),
            Document.filename.label("document_filename"),
            DocumentChunk.chunk_index.label("chunk_index"),
            DocumentChunk.text.label("chunk_text"),
            *extra,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == org_id,
            Document.organization_id == org_id,
            Document.status == "ready",
        )
    )


def _to_chunk(row: Any) -> RetrievalChunk:
    return RetrievalChunk(
        chunk_id=row.chunk_id,
        document_id=row.document_id,
        document_filename=row.document_filename,
        chunk_index=row.chunk_index,
        chunk_text=row.chunk_text,
    )


async def _vector_search(
    db: AsyncSession, org_id: uuid.UUID, question: str, limit: int
) -> list[tuple[RetrievalChunk, float]]:
    [query_vector] = await embed_texts([question])
    distance = DocumentChunk.embedding.cosine_distance(query_vector)
    result = await db.execute(
        _base_select(org_id, distance.label("distance"))
        .where(DocumentChunk.embedding.is_not(None))
        .order_by(distance)
        .limit(limit)
    )
    return [(_to_chunk(row), float(row.distance)) for row in result]


async def _keyword_search(
    db: AsyncSession, org_id: uuid.UUID, question: str, limit: int
) -> list[tuple[RetrievalChunk, float]]:
    query_text = keyword_query(question)
    if query_text is None:
        return []
    tsquery = func.to_tsquery("english", query_text)
    rank = func.ts_rank_cd(DocumentChunk.search_vector, tsquery)
    result = await db.execute(
        _base_select(org_id, rank.label("rank"))
        .where(DocumentChunk.search_vector.op("@@")(tsquery))
        .order_by(rank.desc(), DocumentChunk.chunk_index)
        .limit(limit)
    )
    return [(_to_chunk(row), float(row.rank)) for row in result]


def rrf_fuse(
    vector_hits: list[tuple[RetrievalChunk, float]],
    keyword_hits: list[tuple[RetrievalChunk, float]],
    k: int,
) -> list[RetrievalChunk]:
    """Merge two ranked lists with Reciprocal Rank Fusion and keep the top k."""
    merged: dict[uuid.UUID, RetrievalChunk] = {}
    for rank, (chunk, distance) in enumerate(vector_hits, start=1):
        item = merged.setdefault(chunk.chunk_id, chunk)
        item.distance = distance
        item.score += 1.0 / (RRF_K + rank)
    for rank, (chunk, keyword_rank) in enumerate(keyword_hits, start=1):
        item = merged.setdefault(chunk.chunk_id, chunk)
        item.keyword_rank = keyword_rank
        item.score += 1.0 / (RRF_K + rank)
    ordered = sorted(merged.values(), key=lambda c: c.score, reverse=True)
    return ordered[:k]


async def search_chunks(
    db: AsyncSession,
    org_id: uuid.UUID,
    question: str,
    k: int = 5,
) -> list[RetrievalChunk]:
    """Hybrid search over one organization's chunks; returns at most k, best first."""
    if not question.strip():
        return []
    candidates = max(k * 4, 20)
    vector_hits = await _vector_search(db, org_id, question, candidates)
    keyword_hits = await _keyword_search(db, org_id, question, candidates)
    return rrf_fuse(vector_hits, keyword_hits, k)


# --- Answering: retrieve, gate, generate, cite ---

_CITATION = re.compile(r"\[(\d+)\]")


@dataclass
class Citation:
    n: int  # the [n] marker used in the answer
    document_id: uuid.UUID
    document_filename: str
    chunk_index: int
    text: str


@dataclass
class RagAnswer:
    answer: str
    found: bool
    citations: list[Citation] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0


def cited_numbers(answer: str, available: int) -> list[int]:
    """The [n] markers in the answer, in order of first use, ignoring made-up numbers."""
    numbers = [int(m) for m in _CITATION.findall(answer)]
    return [n for n in dict.fromkeys(numbers) if 1 <= n <= available]


async def answer_question(
    db: AsyncSession,
    org_id: uuid.UUID,
    question: str,
    k: int = 5,
    history: list[Turn] | None = None,
    retrieval_query: str | None = None,
) -> RagAnswer:
    """Answer from this organization's documents only, with numbered citations.

    If nothing relevant is found, the LLM is not called at all: we answer
    "not found" directly (cheaper, and it cannot make something up).
    """
    chunks = await search_chunks(db, org_id, retrieval_query or question, k)
    relevant = [c for c in chunks if c.is_relevant]
    if not relevant:
        return RagAnswer(answer=NOT_FOUND_ANSWER, found=False)

    sources = [
        Source(n=i, filename=c.document_filename, text=c.chunk_text)
        for i, c in enumerate(relevant, start=1)
    ]
    result = await get_llm().answer(question, sources, history or [])
    text = result.text.strip()
    found = bool(text) and NOT_FOUND_ANSWER.lower() not in text.lower()
    citations: list[Citation] = []
    if found:
        # If the model forgot to cite, fall back to every source it was given.
        numbers = cited_numbers(text, len(relevant)) or list(range(1, len(relevant) + 1))
        citations = [
            Citation(
                n=n,
                document_id=relevant[n - 1].document_id,
                document_filename=relevant[n - 1].document_filename,
                chunk_index=relevant[n - 1].chunk_index,
                text=relevant[n - 1].chunk_text,
            )
            for n in numbers
        ]
    return RagAnswer(
        answer=text if found else NOT_FOUND_ANSWER,
        found=found,
        citations=citations,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
    )
