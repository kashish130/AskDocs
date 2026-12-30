"""CloudflareEmbedder against a fake Cloudflare API: no key and no network needed.

httpx.MockTransport stands in for the internet. It hands each request to a function
in this file, which records it and returns a response shaped like Cloudflare's.
"""

import json
import math

import httpx
import pytest

from app import embeddings
from app.config import settings
from app.embeddings import (
    EMBEDDING_DIMENSION,
    CloudflareEmbedder,
    EmbeddingUnavailableError,
    get_embedder,
)

pytestmark = pytest.mark.anyio

ACCOUNT = "acct123"
TOKEN = "test-token"


def raw_vector(i: int) -> list[float]:
    """A 384-number vector that is NOT of length 1 (its length is 5), like raw model output."""
    vec = [0.0] * EMBEDDING_DIMENSION
    vec[i % EMBEDDING_DIMENSION] = 3.0
    vec[(i + 1) % EMBEDDING_DIMENSION] = 4.0
    return vec


def ok_response(n: int, offset: int = 0) -> httpx.Response:
    data = [raw_vector(offset + i) for i in range(n)]
    body = {
        "result": {"shape": [n, EMBEDDING_DIMENSION], "data": data, "pooling": "cls"},
        "success": True,
        "errors": [],
        "messages": [],
    }
    return httpx.Response(200, json=body)


class FakeCloudflare:
    """Records every request and answers with one vector per text sent."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.sent_so_far = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        n = len(json.loads(request.content)["text"])
        response = ok_response(n, offset=self.sent_so_far)
        self.sent_so_far += n
        return response


def embedder_with(handler: object) -> CloudflareEmbedder:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    return CloudflareEmbedder(ACCOUNT, TOKEN, transport=transport)


async def test_sends_the_right_request_and_normalises_the_vectors() -> None:
    fake = FakeCloudflare()

    vectors = await embedder_with(fake).embed(["first text", "second text"])

    [request] = fake.requests
    assert request.method == "POST"
    assert str(request.url) == (
        "https://api.cloudflare.com/client/v4/accounts/acct123/ai/run/@cf/baai/bge-small-en-v1.5"
    )
    assert request.headers["Authorization"] == "Bearer test-token"
    # CLS pooling matches the original model, so these vectors match BgeEmbedder's.
    assert json.loads(request.content) == {"text": ["first text", "second text"], "pooling": "cls"}

    assert len(vectors) == 2
    for v in vectors:
        assert len(v) == EMBEDDING_DIMENSION
        assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0)
    # (3, 4) has length 5, so normalising gives (0.6, 0.8).
    assert vectors[0][0] == pytest.approx(0.6)
    assert vectors[0][1] == pytest.approx(0.8)


async def test_more_than_100_texts_go_in_batches_and_keep_their_order() -> None:
    fake = FakeCloudflare()
    texts = [f"text {i}" for i in range(250)]

    vectors = await embedder_with(fake).embed(texts)

    batch_sizes = [len(json.loads(r.content)["text"]) for r in fake.requests]
    assert batch_sizes == [100, 100, 50]
    assert len(vectors) == 250
    # Text i was answered with raw_vector(i): its 3.0 sits at position i.
    assert vectors[0][0] == pytest.approx(0.6)
    assert vectors[249][249] == pytest.approx(0.6)


async def test_no_texts_means_no_request() -> None:
    fake = FakeCloudflare()

    assert await embedder_with(fake).embed([]) == []
    assert fake.requests == []


async def test_an_error_status_raises_with_cloudflares_message() -> None:
    def reject(request: httpx.Request) -> httpx.Response:
        body = {
            "result": None,
            "success": False,
            "errors": [{"code": 10000, "message": "Authentication error"}],
        }
        return httpx.Response(401, json=body)

    with pytest.raises(EmbeddingUnavailableError, match="401: Authentication error") as caught:
        await embedder_with(reject).embed(["hello"])
    assert TOKEN not in str(caught.value)


async def test_a_network_failure_raises() -> None:
    def no_network(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host", request=request)

    with pytest.raises(EmbeddingUnavailableError, match="ConnectError"):
        await embedder_with(no_network).embed(["hello"])


async def test_a_body_that_is_not_json_raises() -> None:
    def html(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="<html>Bad gateway</html>")

    with pytest.raises(EmbeddingUnavailableError, match="502"):
        await embedder_with(html).embed(["hello"])


@pytest.mark.parametrize(
    "data",
    [
        [[0.1, 0.2]],  # wrong dimension
        [raw_vector(0), raw_vector(1)],  # two vectors for one text
        "not a list",
    ],
)
async def test_vectors_of_the_wrong_shape_raise(data: object) -> None:
    def odd(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"result": {"data": data}, "success": True, "errors": []})

    with pytest.raises(EmbeddingUnavailableError, match="unexpected shape"):
        await embedder_with(odd).embed(["hello"])


@pytest.mark.parametrize(("account", "token"), [("", TOKEN), (ACCOUNT, ""), ("", "")])
def test_missing_credentials_raise(account: str, token: str) -> None:
    with pytest.raises(EmbeddingUnavailableError, match="CF_ACCOUNT_ID and CF_API_TOKEN"):
        CloudflareEmbedder(account, token)


def test_settings_choose_the_cloudflare_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "embedding_backend", "cloudflare")
    monkeypatch.setattr(settings, "cf_account_id", ACCOUNT)
    monkeypatch.setattr(settings, "cf_api_token", TOKEN)

    assert isinstance(get_embedder(), CloudflareEmbedder)


def test_l2_normalize_leaves_a_zero_vector_alone() -> None:
    assert embeddings.l2_normalize([0.0, 0.0]) == [0.0, 0.0]
