from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

from app.usage import PLANS, month_start

pytestmark = pytest.mark.anyio

Login = Callable[[str], Awaitable[dict[str, str]]]
DOC = ("pricing.txt", b"The Pro plan costs 50 dollars per month.", "text/plain")


async def _org(client: AsyncClient, login_as: Login) -> tuple[dict[str, str], str]:
    headers = await login_as("alice@example.com")
    org = (await client.post("/orgs", json={"name": "Acme"}, headers=headers)).json()
    return headers, org["id"]


def _limit(monkeypatch: pytest.MonkeyPatch, **changes: int) -> None:
    monkeypatch.setitem(PLANS, "free", replace(PLANS["free"], **changes))


def test_month_start() -> None:
    assert month_start(datetime(2026, 12, 18, 15, 30, tzinfo=UTC)) == datetime(
        2026, 12, 1, tzinfo=UTC
    )


async def test_usage_report_counts_questions_and_documents(
    client: AsyncClient, login_as: Login
) -> None:
    headers, org_id = await _org(client, login_as)
    await client.post(f"/orgs/{org_id}/documents", headers=headers, files={"file": DOC})
    for _ in range(2):
        await client.post(
            f"/orgs/{org_id}/ask", headers=headers, json={"question": "Pro plan cost?"}
        )

    usage = (await client.get(f"/orgs/{org_id}/usage", headers=headers)).json()

    assert usage["plan"] == "free"
    assert usage["questions_used"] == 2
    assert usage["documents_used"] == 1
    assert usage["documents_limit"] == PLANS["free"].max_documents
    assert usage["prompt_tokens"] > 0
    assert usage["completion_tokens"] > 0


async def test_rate_limit_per_minute_returns_429(
    client: AsyncClient, login_as: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    _limit(monkeypatch, questions_per_minute=2)
    headers, org_id = await _org(client, login_as)
    ask = {"question": "anything?"}

    codes = [
        (await client.post(f"/orgs/{org_id}/ask", headers=headers, json=ask)).status_code
        for _ in range(3)
    ]
    limited = await client.post(f"/orgs/{org_id}/ask", headers=headers, json=ask)

    assert codes == [200, 200, 429]
    assert limited.headers["Retry-After"] == "60"


async def test_rate_limit_is_per_user(
    client: AsyncClient, login_as: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    _limit(monkeypatch, questions_per_minute=1)
    alice, org_id = await _org(client, login_as)
    bob = await login_as("bob@example.com")
    await client.post(f"/orgs/{org_id}/members", headers=alice, json={"email": "bob@example.com"})
    ask = {"question": "anything?"}

    await client.post(f"/orgs/{org_id}/ask", headers=alice, json=ask)
    bob_resp = await client.post(f"/orgs/{org_id}/ask", headers=bob, json=ask)

    assert bob_resp.status_code == 200


async def test_monthly_quota_returns_402(
    client: AsyncClient, login_as: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    _limit(monkeypatch, questions_per_month=1)
    headers, org_id = await _org(client, login_as)
    ask = {"question": "anything?"}

    first = await client.post(f"/orgs/{org_id}/ask", headers=headers, json=ask)
    second = await client.post(f"/orgs/{org_id}/ask", headers=headers, json=ask)

    assert first.status_code == 200
    assert second.status_code == 402


async def test_conversation_questions_count_towards_quota(
    client: AsyncClient, login_as: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    _limit(monkeypatch, questions_per_month=1)
    headers, org_id = await _org(client, login_as)
    await client.post(f"/orgs/{org_id}/ask", headers=headers, json={"question": "anything?"})
    cid = (await client.post(f"/orgs/{org_id}/conversations", headers=headers, json={})).json()[
        "id"
    ]

    resp = await client.post(
        f"/orgs/{org_id}/conversations/{cid}/messages", headers=headers, json={"question": "hi?"}
    )

    assert resp.status_code == 402


async def test_document_limit_returns_402(
    client: AsyncClient, login_as: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    _limit(monkeypatch, max_documents=1)
    headers, org_id = await _org(client, login_as)

    first = await client.post(f"/orgs/{org_id}/documents", headers=headers, files={"file": DOC})
    second = await client.post(
        f"/orgs/{org_id}/documents",
        headers=headers,
        files={"file": ("other.txt", b"something else", "text/plain")},
    )

    assert first.status_code == 201
    assert second.status_code == 402


async def test_usage_requires_membership(client: AsyncClient, login_as: Login) -> None:
    _, org_id = await _org(client, login_as)
    outsider = await login_as("mallory@example.com")

    resp = await client.get(f"/orgs/{org_id}/usage", headers=outsider)

    assert resp.status_code == 404


async def test_usage_works_under_rls(rls_client: AsyncClient, rls_login_as: Login) -> None:
    headers, org_id = await _org(rls_client, rls_login_as)
    await rls_client.post(f"/orgs/{org_id}/ask", headers=headers, json={"question": "hi?"})

    usage = (await rls_client.get(f"/orgs/{org_id}/usage", headers=headers)).json()

    assert usage["questions_used"] == 1
