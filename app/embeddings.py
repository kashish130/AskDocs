"""Turn text into vectors.

Two interchangeable embedders share one small interface (the `Embedder` Protocol):
- BgeEmbedder: the real BAAI/bge-small-en-v1.5 model (needs the `ml` dependency group).
- FakeEmbedder: a tiny deterministic "bag of words" hash. No download, no torch.
  Texts that share words get similar vectors, which is enough for tests and CI.
"""

import asyncio
import hashlib
import math
import re
from functools import lru_cache
from typing import TYPE_CHECKING, Protocol

from app.config import settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBEDDING_DIMENSION = 384

STOPWORDS = frozenset(
    "a an and are as at be by can do does for from has have how i in is it its me my "
    "of on or our so that the their there this to us was we what when where which who "
    "why will with you your".split()
)
_WORD = re.compile(r"[a-z0-9]+")


def content_words(text: str) -> list[str]:
    """Lower-case words, without filler words and one-letter fragments (digits stay)."""
    return [
        w for w in _WORD.findall(text.lower()) if w not in STOPWORDS and (len(w) > 1 or w.isdigit())
    ]


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


@lru_cache(maxsize=1)
def _get_model() -> "SentenceTransformer":
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME)


def _bge_embed_sync(texts: list[str]) -> list[list[float]]:
    model = _get_model()
    embeddings = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
    return [v.tolist() for v in embeddings]


class BgeEmbedder:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await asyncio.to_thread(_bge_embed_sync, texts)


def _bucket(word: str) -> int:
    digest = hashlib.sha1(word.encode()).digest()
    return int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSION


def _fake_vector(text: str) -> list[float]:
    vec = [0.0] * EMBEDDING_DIMENSION
    for word in content_words(text):
        vec[_bucket(word)] += 1.0
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        # An all-zero vector has no direction (cosine distance would be NaN).
        vec[0] = 1.0
        return vec
    return [x / norm for x in vec]


class FakeEmbedder:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [_fake_vector(t) for t in texts]


_bge = BgeEmbedder()


def get_embedder() -> Embedder:
    """Pick the embedder from settings at call time (tests can switch it)."""
    if settings.embedding_backend == "fake":
        return FakeEmbedder()
    return _bge


async def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    return await get_embedder().embed(texts)
