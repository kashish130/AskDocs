"""Evaluation harness: measure how well AskDocs answers a fixed set of golden questions.

It talks to the API over HTTP like a real client would (any httpx.AsyncClient: a real
server, or the app in-process). Steps:
1. sign up a throwaway user, create an organization, upload the dataset's documents;
2. ask every golden question;
3. score each answer and summarise.

Metrics (answerable = the documents contain the answer):
- retrieval_hit_rate:  answerable questions where the expected document was cited
- answer_accuracy:     answerable questions whose answer contains every expected phrase
- false_refusal_rate:  answerable questions answered "not found" (lower is better)
- refusal_accuracy:    unanswerable questions correctly answered "not found"
- latency p50 / p95 in milliseconds
"""

import asyncio
import json
import statistics
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from httpx import AsyncClient

CONTENT_TYPES = {
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
DEFAULT_DATASET = Path(__file__).parent / "dataset"
MAX_RATE_LIMIT_RETRIES = 3


@dataclass
class GoldenItem:
    id: str
    question: str
    answerable: bool
    expected_document: str | None = None
    expected_answer_contains: list[str] = field(default_factory=list)


@dataclass
class ItemResult:
    id: str
    question: str
    answerable: bool
    found: bool
    answer: str
    cited_documents: list[str]
    latency_ms: float
    retrieval_hit: bool | None  # None for unanswerable questions
    answer_correct: bool | None
    refusal_correct: bool  # said "not found" exactly when it should


@dataclass
class EvalReport:
    summary: dict[str, float | int]
    results: list[ItemResult]
    config: dict[str, Any]

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


class EvalSetupError(RuntimeError):
    pass


def load_golden(path: Path) -> list[GoldenItem]:
    items = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            items.append(GoldenItem(**json.loads(line)))
        except (json.JSONDecodeError, TypeError) as e:
            raise ValueError(f"{path}:{line_no}: bad golden item: {e}") from e
    return items


def score(item: GoldenItem, body: dict[str, Any], latency_ms: float) -> ItemResult:
    found = bool(body["found"])
    answer = str(body["answer"])
    cited = [str(c["document_filename"]) for c in body["citations"]]
    if item.answerable:
        retrieval_hit: bool | None = item.expected_document in cited
        answer_correct: bool | None = found and all(
            phrase.lower() in answer.lower() for phrase in item.expected_answer_contains
        )
        refusal_correct = found
    else:
        retrieval_hit = answer_correct = None
        refusal_correct = not found
    return ItemResult(
        id=item.id,
        question=item.question,
        answerable=item.answerable,
        found=found,
        answer=answer,
        cited_documents=cited,
        latency_ms=round(latency_ms, 1),
        retrieval_hit=retrieval_hit,
        answer_correct=answer_correct,
        refusal_correct=refusal_correct,
    )


def _rate(values: list[bool]) -> float:
    return round(sum(values) / len(values), 3) if values else 0.0


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    return round(statistics.quantiles(values, n=100, method="inclusive")[int(pct) - 1], 1)


def summarize(results: list[ItemResult]) -> dict[str, float | int]:
    answerable = [r for r in results if r.answerable]
    unanswerable = [r for r in results if not r.answerable]
    latencies = [r.latency_ms for r in results]
    return {
        "questions": len(results),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "retrieval_hit_rate": _rate([bool(r.retrieval_hit) for r in answerable]),
        "answer_accuracy": _rate([bool(r.answer_correct) for r in answerable]),
        "false_refusal_rate": _rate([not r.found for r in answerable]),
        "refusal_accuracy": _rate([r.refusal_correct for r in unanswerable]),
        "latency_p50_ms": _percentile(latencies, 50),
        "latency_p95_ms": _percentile(latencies, 95),
    }


async def _create_org_with_documents(
    client: AsyncClient, docs_dir: Path, ready_timeout: float
) -> tuple[dict[str, str], str]:
    creds = {"email": f"eval-{uuid.uuid4().hex[:12]}@example.com", "password": uuid.uuid4().hex}
    if (r := await client.post("/auth/signup", json=creds)).status_code != 201:
        raise EvalSetupError(f"signup failed: {r.status_code} {r.text}")
    login = await client.post("/auth/login", json=creds)
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    org = await client.post("/orgs", json={"name": "AskDocs eval"}, headers=headers)
    org_id = str(org.json()["id"])

    files = sorted(p for p in docs_dir.iterdir() if p.suffix.lower() in CONTENT_TYPES)
    if not files:
        raise EvalSetupError(f"no documents in {docs_dir}")
    for path in files:
        resp = await client.post(
            f"/orgs/{org_id}/documents",
            headers=headers,
            files={"file": (path.name, path.read_bytes(), CONTENT_TYPES[path.suffix.lower()])},
        )
        if resp.status_code != 201:
            raise EvalSetupError(f"upload of {path.name} failed: {resp.status_code} {resp.text}")

    # With INGEST_MODE=queue the worker processes uploads in the background: wait for it.
    deadline = time.monotonic() + ready_timeout
    while True:
        docs = (await client.get(f"/orgs/{org_id}/documents", headers=headers)).json()
        statuses = {d["filename"]: d["status"] for d in docs}
        if failed := [name for name, s in statuses.items() if s == "failed"]:
            raise EvalSetupError(f"documents failed to process: {failed}")
        if all(s == "ready" for s in statuses.values()):
            return headers, org_id
        if time.monotonic() > deadline:
            raise EvalSetupError(f"documents not ready after {ready_timeout}s: {statuses}")
        await asyncio.sleep(1)


async def run_eval(
    client: AsyncClient,
    dataset_dir: Path = DEFAULT_DATASET,
    k: int = 5,
    ready_timeout: float = 300.0,
) -> EvalReport:
    items = load_golden(dataset_dir / "golden.jsonl")
    headers, org_id = await _create_org_with_documents(client, dataset_dir / "docs", ready_timeout)

    results = []
    for item in items:
        for _ in range(MAX_RATE_LIMIT_RETRIES + 1):
            start = time.perf_counter()
            resp = await client.post(
                f"/orgs/{org_id}/ask", headers=headers, json={"question": item.question, "k": k}
            )
            latency_ms = (time.perf_counter() - start) * 1000
            if resp.status_code != 429:
                break
            # Rate limited by the plan: wait as the server asks, then try again.
            await asyncio.sleep(min(float(resp.headers.get("Retry-After", "5")), 60.0))
        if resp.status_code != 200:
            raise EvalSetupError(f"/ask failed for {item.id}: {resp.status_code} {resp.text}")
        results.append(score(item, resp.json(), latency_ms))

    return EvalReport(
        summary=summarize(results),
        results=results,
        config={"dataset": str(dataset_dir), "k": k, "organization_id": org_id},
    )


def to_markdown(report: EvalReport) -> str:
    s = report.summary
    lines = [
        "# AskDocs evaluation report",
        "",
        f"Questions: {s['questions']} ({s['answerable']} answerable, "
        f"{s['unanswerable']} unanswerable), k = {report.config['k']}",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Retrieval hit rate | {s['retrieval_hit_rate']:.0%} |",
        f"| Answer accuracy | {s['answer_accuracy']:.0%} |",
        f"| False refusal rate (lower is better) | {s['false_refusal_rate']:.0%} |",
        f"| Refusal accuracy on unanswerable | {s['refusal_accuracy']:.0%} |",
        f"| Latency p50 / p95 | {s['latency_p50_ms']} / {s['latency_p95_ms']} ms |",
        "",
        "## Misses",
        "",
    ]
    misses = [
        r
        for r in report.results
        if not r.refusal_correct or r.retrieval_hit is False or r.answer_correct is False
    ]
    if not misses:
        lines.append("None.")
    for r in misses:
        lines.append(f"- **{r.id}**: {r.question}")
        lines.append(f"  - answer: {r.answer[:200]}")
        lines.append(f"  - cited: {', '.join(r.cited_documents) or '(none)'}")
    return "\n".join(lines) + "\n"
