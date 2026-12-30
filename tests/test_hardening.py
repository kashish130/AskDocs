from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from httpx import AsyncClient

from app.config import settings

pytestmark = pytest.mark.anyio

Login = Callable[[str], Awaitable[dict[str, str]]]
CREDS = {"email": "asha@example.com", "password": "correct-horse-battery"}


# --- Login throttling ---


async def test_login_locks_after_repeated_failures(client: AsyncClient) -> None:
    await client.post("/auth/signup", json=CREDS)
    wrong = {**CREDS, "password": "wrong-password"}

    codes = [
        (await client.post("/auth/login", json=wrong)).status_code
        for _ in range(settings.login_max_failures)
    ]
    locked = await client.post("/auth/login", json=CREDS)  # even the right password

    assert codes == [401] * settings.login_max_failures
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) > 0


async def test_successful_login_resets_failures(client: AsyncClient) -> None:
    await client.post("/auth/signup", json=CREDS)
    wrong = {**CREDS, "password": "wrong-password"}
    for _ in range(settings.login_max_failures - 1):
        await client.post("/auth/login", json=wrong)
    await client.post("/auth/login", json=CREDS)

    for _ in range(settings.login_max_failures - 1):
        await client.post("/auth/login", json=wrong)
    resp = await client.post("/auth/login", json=CREDS)

    assert resp.status_code == 200


# --- Tokens ---


def _token(payload: dict[str, object]) -> str:
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


async def test_token_with_non_uuid_subject_is_401(client: AsyncClient) -> None:
    token = _token({"sub": "not-a-uuid", "exp": datetime.now(UTC) + timedelta(minutes=5)})

    resp = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 401


async def test_token_without_expiry_is_401(client: AsyncClient) -> None:
    await client.post("/auth/signup", json=CREDS)
    login = await client.post("/auth/login", json=CREDS)
    user_id = jwt.decode(
        login.json()["access_token"], settings.jwt_secret, algorithms=[settings.jwt_algorithm]
    )["sub"]

    resp = await client.get(
        "/auth/me", headers={"Authorization": f"Bearer {_token({'sub': user_id})}"}
    )

    assert resp.status_code == 401


# --- Uploads: the content must match the declared type ---


async def _org(client: AsyncClient, login_as: Login, email: str = "alice@example.com") -> tuple:
    headers = await login_as(email)
    org = (await client.post("/orgs", json={"name": "Acme"}, headers=headers)).json()
    return headers, org["id"]


@pytest.mark.parametrize(
    "content_type",
    [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ],
)
async def test_upload_with_wrong_magic_bytes_is_415(
    client: AsyncClient, login_as: Login, content_type: str
) -> None:
    headers, org_id = await _org(client, login_as)

    resp = await client.post(
        f"/orgs/{org_id}/documents",
        headers=headers,
        files={"file": ("evil.pdf", b"MZ\x90\x00 this is an exe", content_type)},
    )

    assert resp.status_code == 415


# --- Deleting documents ---


async def _upload(client: AsyncClient, headers: dict[str, str], org_id: str, body: bytes) -> str:
    resp = await client.post(
        f"/orgs/{org_id}/documents",
        headers=headers,
        files={"file": ("doc.txt", body, "text/plain")},
    )
    assert resp.status_code == 201
    return str(resp.json()["id"])


async def test_uploader_can_delete_document_and_its_file(
    client: AsyncClient, login_as: Login
) -> None:
    headers, org_id = await _org(client, login_as)
    doc_id = await _upload(client, headers, org_id, b"The Pro plan costs 50 dollars.")
    org_dir = Path(settings.storage_dir) / org_id
    assert len(list(org_dir.iterdir())) == 1

    resp = await client.delete(f"/orgs/{org_id}/documents/{doc_id}", headers=headers)
    after = await client.get(f"/orgs/{org_id}/documents/{doc_id}", headers=headers)
    ask = await client.post(
        f"/orgs/{org_id}/ask", headers=headers, json={"question": "Pro plan cost?"}
    )

    assert resp.status_code == 204
    assert after.status_code == 404
    assert list(org_dir.iterdir()) == []
    assert ask.json()["found"] is False  # its chunks are gone too


async def test_member_cannot_delete_someone_elses_document(
    client: AsyncClient, login_as: Login
) -> None:
    owner, org_id = await _org(client, login_as)
    member = await login_as("bob@example.com")
    await client.post(f"/orgs/{org_id}/members", headers=owner, json={"email": "bob@example.com"})
    doc_id = await _upload(client, owner, org_id, b"owner's document")

    resp = await client.delete(f"/orgs/{org_id}/documents/{doc_id}", headers=member)

    assert resp.status_code == 403


async def test_owner_can_delete_members_document(client: AsyncClient, login_as: Login) -> None:
    owner, org_id = await _org(client, login_as)
    member = await login_as("bob@example.com")
    await client.post(f"/orgs/{org_id}/members", headers=owner, json={"email": "bob@example.com"})
    doc_id = await _upload(client, member, org_id, b"member's document")

    resp = await client.delete(f"/orgs/{org_id}/documents/{doc_id}", headers=owner)

    assert resp.status_code == 204


async def test_cannot_delete_other_orgs_document(client: AsyncClient, login_as: Login) -> None:
    a, org_a = await _org(client, login_as, "alice@example.com")
    b, org_b = await _org(client, login_as, "bob@example.com")
    doc_b = await _upload(client, b, org_b, b"bob's document")

    resp = await client.delete(f"/orgs/{org_a}/documents/{doc_b}", headers=a)

    assert resp.status_code == 404


async def test_delete_works_under_rls(rls_client: AsyncClient, rls_login_as: Login) -> None:
    headers, org_id = await _org(rls_client, rls_login_as)
    doc_id = await _upload(rls_client, headers, org_id, b"rls document")

    resp = await rls_client.delete(f"/orgs/{org_id}/documents/{doc_id}", headers=headers)

    assert resp.status_code == 204


# --- LLM outage and headers ---


async def test_llm_outage_returns_503(
    client: AsyncClient, login_as: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers, org_id = await _org(client, login_as)
    await _upload(client, headers, org_id, b"The Pro plan costs 50 dollars.")
    monkeypatch.setattr(settings, "llm_backend", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "")  # unreachable model

    resp = await client.post(
        f"/orgs/{org_id}/ask", headers=headers, json={"question": "Pro plan cost?"}
    )

    assert resp.status_code == 503
    assert "Retry-After" in resp.headers


async def test_embedding_outage_on_ask_returns_503(
    client: AsyncClient, login_as: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers, org_id = await _org(client, login_as)
    await _upload(client, headers, org_id, b"The Pro plan costs 50 dollars.")
    monkeypatch.setattr(settings, "embedding_backend", "cloudflare")
    monkeypatch.setattr(settings, "cf_api_token", "")  # unreachable embedding service

    resp = await client.post(
        f"/orgs/{org_id}/ask", headers=headers, json={"question": "Pro plan cost?"}
    )

    assert resp.status_code == 503
    assert "Retry-After" in resp.headers


async def test_embedding_outage_on_upload_returns_503(
    client: AsyncClient, login_as: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers, org_id = await _org(client, login_as)
    monkeypatch.setattr(settings, "ingest_mode", "inline")  # embed inside the request
    monkeypatch.setattr(settings, "embedding_backend", "cloudflare")
    monkeypatch.setattr(settings, "cf_api_token", "")

    resp = await client.post(
        f"/orgs/{org_id}/documents",
        headers=headers,
        files={"file": ("notes.txt", b"Some text to embed.", "text/plain")},
    )

    assert resp.status_code == 503
    listed = await client.get(f"/orgs/{org_id}/documents", headers=headers)
    assert listed.json() == []  # nothing half-saved


async def test_security_headers_and_request_id(client: AsyncClient) -> None:
    resp = await client.get("/health", headers={"X-Request-ID": "abc123"})

    assert resp.headers["X-Request-ID"] == "abc123"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
