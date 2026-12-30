"""Run the golden-set evaluation from the command line.

Against a running API (real models, whatever the server is configured with):
    uv run python -m evals.run --base-url http://localhost:8000

In-process, with the app and database settings from .env (no server needed):
    uv run python -m evals.run --in-process

Writes a JSON and a Markdown report into evals/reports/ and prints the summary.
Use --min-answer-accuracy / --min-refusal-accuracy as a quality gate (exit code 1).
"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from evals.harness import DEFAULT_DATASET, EvalReport, run_eval, to_markdown

REPORTS_DIR = Path(__file__).parent / "reports"


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate AskDocs on a golden question set.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--base-url", help="URL of a running AskDocs API")
    target.add_argument("--in-process", action="store_true", help="run the app in this process")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--out", type=Path, default=REPORTS_DIR)
    parser.add_argument("--min-answer-accuracy", type=float, default=0.0)
    parser.add_argument("--min-refusal-accuracy", type=float, default=0.0)
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> EvalReport:
    if args.in_process:
        from app.main import app

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://eval", timeout=120) as c:
            return await run_eval(c, args.dataset, k=args.k)
    async with AsyncClient(base_url=args.base_url, timeout=120) as c:
        return await run_eval(c, args.dataset, k=args.k)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    report = asyncio.run(_run(args))

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    (args.out / f"eval-{stamp}.json").write_text(report.to_json(), encoding="utf-8")
    markdown = to_markdown(report)
    (args.out / f"eval-{stamp}.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"Reports written to {args.out}")

    s = report.summary
    if s["answer_accuracy"] < args.min_answer_accuracy:
        print(f"FAIL: answer accuracy {s['answer_accuracy']} < {args.min_answer_accuracy}")
        return 1
    if s["refusal_accuracy"] < args.min_refusal_accuracy:
        print(f"FAIL: refusal accuracy {s['refusal_accuracy']} < {args.min_refusal_accuracy}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
