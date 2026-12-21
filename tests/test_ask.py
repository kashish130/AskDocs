import io
import os

import pytest
from reportlab.pdfgen import canvas

from app import rag
from app.llm import NOT_FOUND_ANSWER, normalize_answer
from app.rag import cited_numbers

pytestmark = pytest.mark.anyio

requires_groq = pytest.mark.skipif(
    not os.getenv("GROQ_API_KEY"),
    reason="requires GROQ_API_KEY in the environment",
)

PRICING = (
    "The AskDocs pricing plans are as follows.\n"
    "The Starter plan costs 10 dollars per month and includes 10 documents.\n"
    "The Pro plan costs 50 dollars per month and includes 500 documents.\n"
    "The Enterprise plan is custom priced for organisations with more than 1000 documents."
)


def _make_pdf(text_body: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 750
    for line in text_body.split("\n"):
        c.drawString(72, y, line)
        y -= 14
    c.save()
    return buf.getvalue()


async def _org_with_doc(client, login_as, email, body, filename="pricing.pdf"):
    headers = await login_as(email)
    org = (await client.post("/orgs", json={"name": "Acme"}, headers=headers)).json()
    upload = await client.post(
        f"/orgs/{org['id']}/documents",
        headers=headers,
        files={"file": (filename, _make_pdf(body), "application/pdf")},
    )
    assert upload.status_code == 201
    assert upload.json()["status"] == "ready"
    return headers, org


async def test_ask_answers_from_the_document(client, login_as) -> None:
    headers, org = await _org_with_doc(client, login_as, "alice@example.com", PRICING)

    resp = await client.post(
        f"/orgs/{org['id']}/ask",
        headers=headers,
        json={"question": "How much does the Pro plan cost?"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["found"] is True
    assert "50 dollars" in body["answer"]
    assert "[1]" in body["answer"]
    citation = body["citations"][0]
    assert citation["n"] == 1
    assert citation["document_filename"] == "pricing.pdf"
    assert "50 dollars" in citation["text"]


async def test_unrelated_question_is_not_found_without_calling_the_llm(
    client, login_as, monkeypatch
) -> None:
    headers, org = await _org_with_doc(client, login_as, "alice@example.com", PRICING)

    def no_llm():
        raise AssertionError("the LLM must not be called when nothing is relevant")

    monkeypatch.setattr(rag, "get_llm", no_llm)

    resp = await client.post(
        f"/orgs/{org['id']}/ask",
        headers=headers,
        json={"question": "What is the capital of France?"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body == {"answer": NOT_FOUND_ANSWER, "found": False, "citations": []}


async def test_org_without_documents_gets_not_found(client, login_as) -> None:
    headers = await login_as("alice@example.com")
    org = (await client.post("/orgs", json={"name": "Empty"}, headers=headers)).json()

    resp = await client.post(
        f"/orgs/{org['id']}/ask", headers=headers, json={"question": "Pro plan cost?"}
    )

    assert resp.json()["found"] is False


def test_cited_numbers_ignores_out_of_range_and_repeats() -> None:
    assert cited_numbers("A [2] and B [1][2] and C [9] [0]", available=3) == [2, 1]


async def test_ask_requires_membership(client, login_as) -> None:
    _, org = await _org_with_doc(client, login_as, "alice@example.com", PRICING)
    outsider = await login_as("mallory@example.com")

    resp = await client.post(
        f"/orgs/{org['id']}/ask", headers=outsider, json={"question": "Pro plan cost?"}
    )

    assert resp.status_code == 404


async def test_ask_rejects_empty_question(client, login_as) -> None:
    headers, org = await _org_with_doc(client, login_as, "alice@example.com", PRICING)

    resp = await client.post(f"/orgs/{org['id']}/ask", headers=headers, json={"question": "  "})

    assert resp.status_code == 422


# --- Real models: run only when GROQ_API_KEY is set (never in CI) ---


@requires_groq
async def test_real_llm_answers_with_the_price(client, login_as, real_models) -> None:
    headers, org = await _org_with_doc(client, login_as, "alice@example.com", PRICING)

    resp = await client.post(
        f"/orgs/{org['id']}/ask",
        headers=headers,
        json={"question": "How much does the Pro plan cost?"},
    )

    assert resp.status_code == 200
    assert "50" in resp.json()["answer"]


@requires_groq
async def test_real_llm_declines_unrelated_question(client, login_as, real_models) -> None:
    headers, org = await _org_with_doc(
        client,
        login_as,
        "bob@example.com",
        "This document discusses weather patterns in Antarctica.",
        filename="antarctica.pdf",
    )

    resp = await client.post(
        f"/orgs/{org['id']}/ask",
        headers=headers,
        json={"question": "What is the capital of France?"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert "paris" not in body["answer"].lower()
    assert body["found"] is False


def test_normalize_answer_unifies_citation_styles_and_spaces() -> None:
    raw = "The Pro plan costs\u202f$50\u202fper month\u30101\u3011 and more\uff3b 2 \uff3d."

    assert normalize_answer(raw) == "The Pro plan costs $50 per month[1] and more[2]."
