"""Turn text into vectors.

Three interchangeable embedders share one small interface (the `Embedder` Protocol):
- BgeEmbedder: the real BAAI/bge-small-en-v1.5 model, run in this process
  (needs the `ml` dependency group, i.e. torch).
- CloudflareEmbedder: the same model, run by Cloudflare Workers AI over its REST API.
  No torch here, so the Docker image can be small.
- FakeEmbedder: a tiny deterministic "bag of words" hash. No download, no torch.
  Texts that share words get similar vectors, which is enough for tests and CI.
"""

import asyncio
import hashlib
import math
import re
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Protocol

import httpx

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


class EmbeddingUnavailableError(Exception):
    """The embedding service cannot be used right now (the API returns 503)."""


def l2_normalize(vector: list[float]) -> list[float]:
    """Scale a vector to length 1, as sentence-transformers' normalize_embeddings=True does.

    Stored chunks and questions must be normalised the same way, or cosine distances
    between them would not be comparable.
    """
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        return vector
    return [x / norm for x in vector]


@lru_cache(maxsize=1)
def _get_model() -> "SentenceTransformer":
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as e:
        # The slim Docker image (INSTALL_ML=false) has no torch.
        raise RuntimeError(
            "EMBEDDING_BACKEND=bge needs the ml dependency group (torch). "
            "Install it, or set EMBEDDING_BACKEND=cloudflare."
        ) from e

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


CLOUDFLARE_MODEL = "@cf/baai/bge-small-en-v1.5"
CLOUDFLARE_API = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
CLOUDFLARE_BATCH_SIZE = 100  # the API accepts at most 100 texts in one request


class CloudflareEmbedder:
    """BAAI/bge-small-en-v1.5 run by Cloudflare Workers AI.

    It asks for CLS pooling, which is what the original model (and so BgeEmbedder)
    uses, so vectors from both backends can live in the same table. Cloudflare's
    default, mean pooling, gives vectors that are not comparable with those.
    """

    def __init__(
        self,
        account_id: str,
        api_token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,  # tests pass a fake one
        timeout_seconds: float = 30.0,
    ) -> None:
        if not account_id or not api_token:
            raise EmbeddingUnavailableError(
                "EMBEDDING_BACKEND=cloudflare needs CF_ACCOUNT_ID and CF_API_TOKEN in .env"
            )
        self._url = CLOUDFLARE_API.format(account_id=account_id, model=CLOUDFLARE_MODEL)
        self._headers = {"Authorization": f"Bearer {api_token}"}
        self._transport = transport
        self._timeout = timeout_seconds

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        async with httpx.AsyncClient(
            transport=self._transport, headers=self._headers, timeout=self._timeout
        ) as client:
            for start in range(0, len(texts), CLOUDFLARE_BATCH_SIZE):
                batch = texts[start : start + CLOUDFLARE_BATCH_SIZE]
                vectors.extend(await self._embed_batch(client, batch))
        return vectors

    async def _embed_batch(self, client: httpx.AsyncClient, batch: list[str]) -> list[list[float]]:
        try:
            response = await client.post(self._url, json={"text": batch, "pooling": "cls"})
        except httpx.HTTPError as e:
            raise EmbeddingUnavailableError(f"Cloudflare request failed: {type(e).__name__}") from e

        body = _json_or_none(response)
        if response.status_code != 200 or not isinstance(body, dict) or not body.get("success"):
            raise EmbeddingUnavailableError(
                f"Cloudflare returned HTTP {response.status_code}: {_first_error(body)}"
            )
        result = body.get("result")
        data = result.get("data") if isinstance(result, dict) else None
        if (
            not isinstance(data, list)
            or len(data) != len(batch)
            or any(not isinstance(v, list) or len(v) != EMBEDDING_DIMENSION for v in data)
        ):
            raise EmbeddingUnavailableError("Cloudflare returned vectors of an unexpected shape")
        return [l2_normalize([float(x) for x in vector]) for vector in data]


def _json_or_none(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _first_error(body: Any) -> str:
    """Cloudflare's own error message, e.g. "Authentication error" (never the token)."""
    if isinstance(body, dict):
        errors = body.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            return str(errors[0].get("message", "unknown error"))
    return "unknown error"


@lru_cache(maxsize=4)
def _cloudflare_embedder(account_id: str, api_token: str) -> CloudflareEmbedder:
    return CloudflareEmbedder(account_id, api_token)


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
    if settings.embedding_backend == "cloudflare":
        return _cloudflare_embedder(settings.cf_account_id, settings.cf_api_token)
    return _bge


async def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    return await get_embedder().embed(texts)
