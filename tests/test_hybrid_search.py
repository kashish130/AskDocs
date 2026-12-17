import uuid

import pytest

from app import rag
from app.embeddings import EMBEDDING_DIMENSION
from app.rag import RetrievalChunk, keyword_query, rrf_fuse


def _chunk(name: str) -> RetrievalChunk:
    return RetrievalChunk(
        chunk_id=uuid.uuid5(uuid.NAMESPACE_DNS, name),
        document_id=uuid.uuid4(),
        document_filename=f"{name}.txt",
        chunk_index=0,
        chunk_text=name,
    )


def test_keyword_query_keeps_content_words_only() -> None:
    assert keyword_query("How much does the Pro plan's cost?") == "much | pro | plan | cost"


def test_keyword_query_cannot_inject_tsquery_operators() -> None:
    assert keyword_query("pro & !plan | (cost) <-> x:*") == "pro | plan | cost"


def test_keyword_query_of_only_stopwords_is_none() -> None:
    assert keyword_query("what is the") is None


def test_rrf_prefers_a_chunk_found_by_both_searches() -> None:
    only_vector, only_keyword, both = _chunk("v"), _chunk("k"), _chunk("both")

    fused = rrf_fuse(
        vector_hits=[(only_vector, 0.1), (both, 0.2)],
        keyword_hits=[(only_keyword, 0.9), (both, 0.5)],
        k=3,
    )

    assert fused[0].chunk_id == both.chunk_id
    assert fused[0].distance == 0.2
    assert fused[0].keyword_rank == 0.5


def test_rrf_respects_k() -> None:
    hits = [(_chunk(str(i)), 0.1) for i in range(10)]

    assert len(rrf_fuse(hits, [], k=3)) == 3


FILLER = (
    "Employees should keep their desks tidy and lock their screens when they step away. "
    "Coffee machines are cleaned every morning by the facilities team. "
)


@pytest.mark.anyio
async def test_keyword_search_finds_exact_code_when_vectors_are_useless(
    client, login_as, monkeypatch
) -> None:
    # Three chunks of filler, one of which hides an error code.
    body = FILLER * 6 + "Error ZX481 means the badge reader is offline. " + FILLER * 12
    headers = await login_as("alice@example.com")
    org = (await client.post("/orgs", json={"name": "Acme"}, headers=headers)).json()
    upload = await client.post(
        f"/orgs/{org['id']}/documents",
        headers=headers,
        files={"file": ("handbook.txt", body.encode(), "text/plain")},
    )
    assert upload.status_code == 201

    # Make the question's vector meaningless, so only keyword search can find the chunk.
    async def constant_vector(texts: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]

    monkeypatch.setattr(rag, "embed_texts", constant_vector)

    resp = await client.post(
        f"/orgs/{org['id']}/ask", headers=headers, json={"question": "What is ZX481?", "k": 1}
    )

    assert resp.status_code == 200
    assert "ZX481" in resp.json()["citations"][0]["text"]
