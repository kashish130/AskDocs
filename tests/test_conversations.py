from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio

Login = Callable[[str], Awaitable[dict[str, str]]]

PRICING = (
    b"The Starter plan costs 10 dollars per month. "
    b"The Pro plan costs 50 dollars per month. "
    b"Refunds are possible within 14 days of purchase."
)


async def _org_with_doc(client: AsyncClient, login_as: Login) -> tuple[dict[str, str], str]:
    headers = await login_as("alice@example.com")
    org = (await client.post("/orgs", json={"name": "Acme"}, headers=headers)).json()
    up = await client.post(
        f"/orgs/{org['id']}/documents",
        headers=headers,
        files={"file": ("pricing.txt", PRICING, "text/plain")},
    )
    assert up.status_code == 201
    return headers, org["id"]


async def _ask(
    client: AsyncClient, headers: dict[str, str], org_id: str, cid: str, q: str
) -> dict[str, Any]:
    resp = await client.post(
        f"/orgs/{org_id}/conversations/{cid}/messages", headers=headers, json={"question": q}
    )
    assert resp.status_code == 201, resp.text
    return dict(resp.json())


async def test_conversation_round_trip(client: AsyncClient, login_as: Login) -> None:
    headers, org_id = await _org_with_doc(client, login_as)
    created = await client.post(f"/orgs/{org_id}/conversations", headers=headers, json={})
    assert created.status_code == 201
    cid = created.json()["id"]
    assert created.json()["title"] is None

    first = await _ask(client, headers, org_id, cid, "How much does the Pro plan cost?")
    second = await _ask(client, headers, org_id, cid, "And the Starter plan?")

    assert "50 dollars" in first["answer"]["content"]
    assert first["answer"]["found"] is True
    assert first["answer"]["citations"][0]["document_filename"] == "pricing.txt"
    assert "10 dollars" in second["answer"]["content"]

    detail = (await client.get(f"/orgs/{org_id}/conversations/{cid}", headers=headers)).json()
    assert detail["title"] == "How much does the Pro plan cost?"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][0]["content"] == "How much does the Pro plan cost?"
    assert detail["messages"][1]["citations"][0]["n"] == 1


async def test_not_found_answer_is_saved_with_found_false(
    client: AsyncClient, login_as: Login
) -> None:
    headers, org_id = await _org_with_doc(client, login_as)
    cid = (await client.post(f"/orgs/{org_id}/conversations", headers=headers, json={})).json()[
        "id"
    ]

    exchange = await _ask(client, headers, org_id, cid, "What is the capital of France?")

    assert exchange["answer"]["found"] is False
    assert exchange["answer"]["citations"] == []


async def test_list_shows_only_my_conversations(client: AsyncClient, login_as: Login) -> None:
    alice, org_id = await _org_with_doc(client, login_as)
    bob = await login_as("bob@example.com")
    await client.post(f"/orgs/{org_id}/members", headers=alice, json={"email": "bob@example.com"})
    await client.post(f"/orgs/{org_id}/conversations", headers=alice, json={"title": "Alice's"})
    await client.post(f"/orgs/{org_id}/conversations", headers=bob, json={"title": "Bob's"})

    mine = (await client.get(f"/orgs/{org_id}/conversations", headers=alice)).json()

    assert [c["title"] for c in mine] == ["Alice's"]


async def test_other_member_cannot_read_or_post_to_my_conversation(
    client: AsyncClient, login_as: Login
) -> None:
    alice, org_id = await _org_with_doc(client, login_as)
    bob = await login_as("bob@example.com")
    await client.post(f"/orgs/{org_id}/members", headers=alice, json={"email": "bob@example.com"})
    cid = (await client.post(f"/orgs/{org_id}/conversations", headers=alice, json={})).json()["id"]

    read = await client.get(f"/orgs/{org_id}/conversations/{cid}", headers=bob)
    post = await client.post(
        f"/orgs/{org_id}/conversations/{cid}/messages", headers=bob, json={"question": "Hi?"}
    )

    assert read.status_code == 404
    assert post.status_code == 404


async def test_delete_conversation(client: AsyncClient, login_as: Login) -> None:
    headers, org_id = await _org_with_doc(client, login_as)
    cid = (await client.post(f"/orgs/{org_id}/conversations", headers=headers, json={})).json()[
        "id"
    ]
    await _ask(client, headers, org_id, cid, "How much does the Pro plan cost?")

    deleted = await client.delete(f"/orgs/{org_id}/conversations/{cid}", headers=headers)
    again = await client.get(f"/orgs/{org_id}/conversations/{cid}", headers=headers)

    assert deleted.status_code == 204
    assert again.status_code == 404


async def test_conversations_work_under_rls(rls_client: AsyncClient, rls_login_as: Login) -> None:
    headers, org_id = await _org_with_doc(rls_client, rls_login_as)
    cid = (await rls_client.post(f"/orgs/{org_id}/conversations", headers=headers, json={})).json()[
        "id"
    ]

    exchange = await _ask(rls_client, headers, org_id, cid, "How much does the Pro plan cost?")
    detail = await rls_client.get(f"/orgs/{org_id}/conversations/{cid}", headers=headers)

    assert "50 dollars" in exchange["answer"]["content"]
    assert len(detail.json()["messages"]) == 2
