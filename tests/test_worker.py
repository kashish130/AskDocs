"""The background worker, run against the real migrated database as askdocs_app."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import ingest
from app.config import settings
from app.storage import get_storage
from app.worker import claim_next_job, retry_delay, run_once
from tests.conftest import RLS_TEST_DB

pytestmark = pytest.mark.anyio

Login = Callable[[str], Awaitable[dict[str, str]]]
Factory = async_sessionmaker[AsyncSession]


@pytest.fixture(autouse=True)
def queue_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ingest_mode", "queue")
    monkeypatch.setattr(settings, "ingest_retry_base_seconds", 0)  # retry immediately
    monkeypatch.setattr(settings, "ingest_max_attempts", 2)


async def _upload(
    client: AsyncClient, login_as: Login, body: bytes = b"The Pro plan costs 50 dollars."
) -> tuple[dict[str, str], str, dict[str, Any]]:
    headers = await login_as("alice@example.com")
    org = (await client.post("/orgs", json={"name": "Acme"}, headers=headers)).json()
    resp = await client.post(
        f"/orgs/{org['id']}/documents",
        headers=headers,
        files={"file": ("pricing.txt", body, "text/plain")},
    )
    assert resp.status_code == 201
    return headers, org["id"], resp.json()


async def _doc(
    client: AsyncClient, headers: dict[str, str], org_id: str, doc_id: str
) -> dict[str, Any]:
    return dict((await client.get(f"/orgs/{org_id}/documents/{doc_id}", headers=headers)).json())


async def _break_embeddings(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(texts: list[str]) -> list[list[float]]:
        raise ConnectionError("model server unreachable")

    monkeypatch.setattr(ingest, "embed_texts", broken)


def test_retry_delay_doubles(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ingest_retry_base_seconds", 10)

    assert [retry_delay(n).total_seconds() for n in (1, 2, 3)] == [10, 20, 40]


async def test_upload_is_queued_then_worker_makes_it_ready(
    rls_client: AsyncClient, rls_login_as: Login, rls_session_factory: Factory
) -> None:
    headers, org_id, doc = await _upload(rls_client, rls_login_as)
    assert doc["status"] == "queued"

    assert await run_once(rls_session_factory, get_storage()) is True
    assert await run_once(rls_session_factory, get_storage()) is False  # queue now empty

    assert (await _doc(rls_client, headers, org_id, doc["id"]))["status"] == "ready"
    ask = await rls_client.post(
        f"/orgs/{org_id}/ask", headers=headers, json={"question": "Pro plan cost?"}
    )
    assert "50 dollars" in ask.json()["answer"]


async def test_failure_is_retried_then_marked_failed(
    rls_client: AsyncClient,
    rls_login_as: Login,
    rls_session_factory: Factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, org_id, doc = await _upload(rls_client, rls_login_as)
    await _break_embeddings(monkeypatch)

    await run_once(rls_session_factory, get_storage())
    after_first = await _doc(rls_client, headers, org_id, doc["id"])
    await run_once(rls_session_factory, get_storage())
    after_second = await _doc(rls_client, headers, org_id, doc["id"])

    assert after_first["status"] == "queued"
    assert "will retry" in after_first["error"]
    assert after_second["status"] == "failed"
    assert "gave up after attempt 2 of 2" in after_second["error"]
    assert "unreachable" not in after_second["error"], "internal details must not leak"


async def test_failure_then_success(
    rls_client: AsyncClient,
    rls_login_as: Login,
    rls_session_factory: Factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, org_id, doc = await _upload(rls_client, rls_login_as)
    with monkeypatch.context() as m:
        await _break_embeddings(m)
        await run_once(rls_session_factory, get_storage())

    await run_once(rls_session_factory, get_storage())

    final = await _doc(rls_client, headers, org_id, doc["id"])
    assert final["status"] == "ready"
    assert final["error"] is None


async def test_bad_file_fails_at_once_without_retry(
    rls_client: AsyncClient, rls_login_as: Login, rls_session_factory: Factory
) -> None:
    headers, org_id, doc = await _upload(rls_client, rls_login_as, body=b"\xff\xfe\x00 not utf8")

    await run_once(rls_session_factory, get_storage())

    assert (await _doc(rls_client, headers, org_id, doc["id"]))["status"] == "failed"
    assert await run_once(rls_session_factory, get_storage()) is False


async def test_expired_lease_is_claimed_again(
    rls_client: AsyncClient, rls_login_as: Login, rls_session_factory: Factory
) -> None:
    _, _, doc = await _upload(rls_client, rls_login_as)
    first = await claim_next_job(rls_session_factory)  # a worker claims it, then "dies"
    assert first is not None
    assert await claim_next_job(rls_session_factory) is None  # lease still held

    admin = create_async_engine(
        make_url(settings.database_url).set(database=RLS_TEST_DB), poolclass=NullPool
    )
    async with admin.begin() as conn:
        await conn.execute(text("UPDATE documents SET locked_until = now() - interval '1 second'"))
    await admin.dispose()

    again = await claim_next_job(rls_session_factory)
    assert again is not None
    assert str(again[0]) == doc["id"]
