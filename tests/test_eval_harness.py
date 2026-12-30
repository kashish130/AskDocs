from dataclasses import replace

import pytest
from httpx import AsyncClient

from app.usage import PLANS
from evals.harness import (
    DEFAULT_DATASET,
    GoldenItem,
    load_golden,
    run_eval,
    score,
    summarize,
    to_markdown,
)


def test_golden_set_loads_and_has_both_kinds() -> None:
    items = load_golden(DEFAULT_DATASET / "golden.jsonl")

    assert len(items) >= 10
    assert any(i.answerable for i in items)
    assert any(not i.answerable for i in items)
    assert len({i.id for i in items}) == len(items), "ids must be unique"
    docs = {p.name for p in (DEFAULT_DATASET / "docs").iterdir()}
    for item in items:
        if item.answerable:
            assert item.expected_document in docs, item.id


def test_score_answerable_hit() -> None:
    item = GoldenItem("q", "How long?", True, "a.md", ["24 days"])
    body = {
        "found": True,
        "answer": "You get 24 Days [1]",
        "citations": [{"document_filename": "a.md"}],
    }

    result = score(item, body, latency_ms=12.0)

    assert result.retrieval_hit is True
    assert result.answer_correct is True
    assert result.refusal_correct is True


def test_score_unanswerable_must_refuse() -> None:
    item = GoldenItem("q", "Capital of France?", False)

    answered = score(item, {"found": True, "answer": "Paris", "citations": []}, 1.0)
    refused = score(item, {"found": False, "answer": "not found", "citations": []}, 1.0)

    assert answered.refusal_correct is False
    assert refused.refusal_correct is True


def test_summarize_rates() -> None:
    hit = score(
        GoldenItem("a", "q", True, "a.md", ["x"]),
        {"found": True, "answer": "x", "citations": [{"document_filename": "a.md"}]},
        10.0,
    )
    miss = score(
        GoldenItem("b", "q", True, "a.md", ["y"]),
        {"found": False, "answer": "no", "citations": []},
        30.0,
    )

    s = summarize([hit, miss])

    assert s["retrieval_hit_rate"] == 0.5
    assert s["answer_accuracy"] == 0.5
    assert s["false_refusal_rate"] == 0.5


@pytest.mark.anyio
async def test_full_eval_run_with_fake_models(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The free plan allows 10 questions a minute; the golden set has more.
    monkeypatch.setitem(PLANS, "free", replace(PLANS["free"], questions_per_minute=1000))

    report = await run_eval(client)

    s = report.summary
    print(to_markdown(report))
    # A regression gate for the offline pipeline (fake embedder + extractive fake LLM).
    assert s["retrieval_hit_rate"] >= 0.9
    assert s["answer_accuracy"] >= 0.8
    assert s["refusal_accuracy"] == 1.0
