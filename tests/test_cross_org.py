"""Org A must never see org B's data.

`client` connects as the database owner, which BYPASSES row-level security, so these
tests prove that the explicit `WHERE organization_id = ...` filters work on their own.
`rls_client` connects as the restricted askdocs_app role, so both layers are active.
"""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio

Login = Callable[[str], Awaitable[dict[str, str]]]

ORG_A_TEXT = b"The Pro plan costs 50 dollars per month. Our secret codename is Bluebird."
ORG_B_TEXT = b"The Falcon project launches in March. The office is in Pune."


async def _setup_two_orgs(client: AsyncClient, login_as: Login) -> dict[str, Any]:
    a = await login_as("alice@example.com")
    b = await login_as("bob@example.com")
    org_a = (await client.post("/orgs", json={"name": "A"}, headers=a)).json()
    org_b = (await client.post("/orgs", json={"name": "B"}, headers=b)).json()
    doc_a = await client.post(
        f"/orgs/{org_a['id']}/documents",
        headers=a,
        files={"file": ("a.txt", ORG_A_TEXT, "text/plain")},
    )
    doc_b = await client.post(
        f"/orgs/{org_b['id']}/documents",
        headers=b,
        files={"file": ("b.txt", ORG_B_TEXT, "text/plain")},
    )
    assert doc_a.status_code == doc_b.status_code == 201
    return {
        "a": a,
        "b": b,
        "org_a": org_a["id"],
        "org_b": org_b["id"],
        "doc_a": doc_a.json()["id"],
        "doc_b": doc_b.json()["id"],
    }


async def _assert_ask_isolated(client: AsyncClient, s: dict[str, Any]) -> None:
    # Bob asks, in his own org, about something only Alice's org knows.
    resp = await client.post(
        f"/orgs/{s['org_b']}/ask",
        headers=s["b"],
        json={"question": "How much does the Pro plan cost? What is the secret codename?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "50 dollars" not in body["answer"]
    assert "Bluebird" not in body["answer"]
    assert {src["document_filename"] for src in body["citations"]} <= {"b.txt"}
    assert all("Bluebird" not in src["text"] for src in body["citations"])


async def test_ask_never_uses_other_org_chunks(client: AsyncClient, login_as: Login) -> None:
    s = await _setup_two_orgs(client, login_as)
    await _assert_ask_isolated(client, s)


async def test_ask_never_uses_other_org_chunks_under_rls(
    rls_client: AsyncClient, rls_login_as: Login
) -> None:
    s = await _setup_two_orgs(rls_client, rls_login_as)
    await _assert_ask_isolated(rls_client, s)


async def test_list_shows_only_own_org(client: AsyncClient, login_as: Login) -> None:
    s = await _setup_two_orgs(client, login_as)

    resp = await client.get(f"/orgs/{s['org_a']}/documents", headers=s["a"])

    assert [d["id"] for d in resp.json()] == [s["doc_a"]]


async def test_get_other_org_doc_via_own_org_is_404(client: AsyncClient, login_as: Login) -> None:
    s = await _setup_two_orgs(client, login_as)

    resp = await client.get(f"/orgs/{s['org_a']}/documents/{s['doc_b']}", headers=s["a"])

    assert resp.status_code == 404


async def test_chunks_of_other_org_doc_via_own_org_is_404(
    client: AsyncClient, login_as: Login
) -> None:
    s = await _setup_two_orgs(client, login_as)

    resp = await client.get(f"/orgs/{s['org_a']}/documents/{s['doc_b']}/chunks", headers=s["a"])

    assert resp.status_code == 404
