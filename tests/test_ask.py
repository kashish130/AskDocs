import io
import os

import pytest
from reportlab.pdfgen import canvas

pytestmark = pytest.mark.anyio

requires_groq = pytest.mark.skipif(
    not os.getenv("GROQ_API_KEY"),
    reason="requires GROQ_API_KEY in the environment",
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


@requires_groq
async def test_ask_returns_answer_and_sources(client, login_as) -> None:
    pdf = _make_pdf(
        "The AskDocs pricing plans are as follows.\n"
        "The Starter plan costs 10 dollars per month and includes 10 documents.\n"
        "The Pro plan costs 50 dollars per month and includes 500 documents.\n"
        "The Enterprise plan is custom priced for organisations with more than 1000 documents."
    )

    headers = await login_as("alice@example.com")
    org = (await client.post("/orgs", json={"name": "Acme"}, headers=headers)).json()

    upload = await client.post(
        f"/orgs/{org['id']}/documents",
        headers=headers,
        files={"file": ("pricing.pdf", pdf, "application/pdf")},
    )

    assert upload.status_code == 201
    assert upload.json()["status"] == "ready"

    resp = await client.post(
        f"/orgs/{org['id']}/ask",
        headers=headers,
        json={"question": "How much does the Pro plan cost?"},
    )

    assert resp.status_code == 200
    body = resp.json()

    # The LLM is non-deterministic, but these are reasonable soft asserts:
    assert isinstance(body["answer"], str)
    assert len(body["answer"]) > 0

    # Should mention "50" somewhere since that's the Pro plan price
    assert "50" in body["answer"], f"Expected the answer to reference $50, got: {body['answer']}"

    # Sources should be a non-empty list
    assert len(body["sources"]) >= 1

    source = body["sources"][0]

    assert source["document_filename"] == "pricing.pdf"
    assert "chunk_index" in source
    assert "text" in source


@requires_groq
async def test_ask_with_no_relevant_docs_declines_to_answer(client, login_as) -> None:

    pdf = _make_pdf("This document discusses weather patterns in Antarctica.")

    headers = await login_as("bob@example.com")

    org = (
        await client.post(
            "/orgs",
            json={"name": "Antarctic Co"},
            headers=headers,
        )
    ).json()

    await client.post(
        f"/orgs/{org['id']}/documents",
        headers=headers,
        files={
            "file": (
                "antarctica.pdf",
                pdf,
                "application/pdf",
            )
        },
    )

    resp = await client.post(
        f"/orgs/{org['id']}/ask",
        headers=headers,
        json={"question": "What is the capital of France?"},
    )

    assert resp.status_code == 200
    body = resp.json()

    # Per the system prompt, LLM should say it doesn't know
    assert (
        "do not have information" in body["answer"].lower()
        or "no information" in body["answer"].lower()
        or "not" in body["answer"].lower()
    )
