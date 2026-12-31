# AskDocs ![CI](https://github.com/kashish130/AskDocs/actions/workflows/ci.yml/badge.svg)

AskDocs is a multi-tenant web service where organisations upload private documents and ask
questions that are answered only from those documents, with citations and a measured
accuracy score.

## Features

- **Organisations and roles**: users belong to organisations as `owner` or `member`.
- **Documents**: upload PDF, DOCX, TXT and Markdown (25 MB max). Text is extracted, split
  into overlapping chunks and embedded with `BAAI/bge-small-en-v1.5`.
- **Hybrid retrieval**: pgvector cosine search and Postgres full-text search, merged
  with Reciprocal Rank Fusion.
- **Answers with citations**: the LLM (`openai/gpt-oss-120b` on Groq, set by `GROQ_MODEL`) sees numbered sources and
  cites them as `[1]`. If nothing relevant is found, AskDocs answers *"I could not find the
  answer in your organization's documents."* without calling the LLM.
- **Saved conversations**: follow-up questions with history. Private to the user.
- **Background processing**: a Postgres-backed job queue and worker, with retries and
  exponential back-off.
- **Plans and usage**: per-user rate limits (429), monthly question quotas and document
  limits (402), token usage per question, and a usage report endpoint.
- **Evaluation harness**: a golden question set scored for retrieval hit rate, answer
  accuracy, refusal accuracy and latency.

## Tenant isolation: two independent locks

1. **Application**: every query filters on `organization_id` explicitly.
2. **Database**: row-level security (RLS) is forced on every tenant table. The API connects
   as the restricted role `askdocs_app`, and each request sets `app.current_org` with
   `SET LOCAL`.

Tests prove each lock on its own. Some run as the table owner, which bypasses RLS, so only
the `WHERE` filter protects them. Others run as `askdocs_app`, with RLS active. Another test
reads Postgres' catalog to check that every table with an `organization_id` column has
forced RLS, a policy and the right grants.

## Architecture

```
client ──HTTP──> FastAPI (app/)                       Postgres 16 + pgvector
                  ├─ auth.py         JWT + argon2      ├─ users, organizations, memberships
                  ├─ orgs.py         orgs, members     ├─ documents      (RLS, job queue)
                  ├─ documents.py    upload/list/del   ├─ document_chunks(RLS, vector + tsvector)
                  ├─ ask.py          one-off question  ├─ conversations, messages (RLS)
                  ├─ conversations.py threads          └─ usage_events   (RLS)
                  ├─ usage.py        plans, limits
                  └─ rag.py          hybrid search -> llm.py (Groq | fake)
worker (app/worker.py) ── claims queued documents ── ingest.py: extract -> chunk -> embed
```

## Quick start (Windows PowerShell)

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), Docker Desktop.

```powershell
Copy-Item .env.example .env
# edit .env: set POSTGRES_PASSWORD (and the same password in DATABASE_URL), JWT_SECRET, GROQ_API_KEY
uv sync
docker compose up -d db
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

Then open http://localhost:8000/docs.

To process uploads in the background instead of inside the request, set `INGEST_MODE=queue`
and run the worker in a second terminal:

```powershell
uv run python -m app.worker
```

### Web app (frontend)

With the API running, start the Next.js app in a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Then open http://localhost:3000. See [frontend/README.md](frontend/README.md) for details.

### Full stack in Docker

```powershell
docker compose up --build
```

This starts the database, runs the migrations once, then starts the API (port 8000) and the
worker. The image contains CPU-only PyTorch and has the embedding model built in.

### Slim image and cloud services (for small hosts)

The full image is about 2.5 GB because of PyTorch. For a host with little memory or disk,
build the slim image (about 480 MB) and let Cloudflare run the embedding model:

```powershell
docker build --build-arg INSTALL_ML=false -t askdocs:slim .
```

| Setting | Values | What it changes |
|---|---|---|
| `EMBEDDING_BACKEND` | `bge` (default), `cloudflare`, `fake` | `cloudflare` calls Workers AI for the same model, `@cf/baai/bge-small-en-v1.5` (needs `CF_ACCOUNT_ID`, `CF_API_TOKEN`) |
| `STORAGE_BACKEND` | `local` (default), `s3` | `s3` keeps uploads in an S3-compatible bucket such as Cloudflare R2 (needs `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`) |

The slim image needs `EMBEDDING_BACKEND=cloudflare`: with `bge` it stops with a clear error
on the first upload or question. The Cloudflare backend asks for CLS pooling and normalises
the vectors, as the local model does, so the two should give very close vectors. Close is not
identical, though: for best results, keep one backend for the life of a database (or upload
the documents again after switching).
With Compose, `$env:INSTALL_ML = "false"` before `docker compose up --build` gives the slim stack.

## API overview

| Method | Path | Who |
|---|---|---|
| POST | `/auth/signup`, `/auth/login` | anyone |
| GET | `/auth/me` | logged in |
| POST / GET | `/orgs` | logged in |
| GET | `/orgs/{org_id}` | member |
| GET / POST | `/orgs/{org_id}/members` | member / owner |
| POST / GET | `/orgs/{org_id}/documents` | member |
| GET | `/orgs/{org_id}/documents/{id}` and `/chunks` | member |
| DELETE | `/orgs/{org_id}/documents/{id}` | uploader or owner |
| POST | `/orgs/{org_id}/ask` | member |
| POST / GET | `/orgs/{org_id}/conversations` | member (own threads) |
| GET / DELETE | `/orgs/{org_id}/conversations/{id}` | thread owner |
| POST | `/orgs/{org_id}/conversations/{id}/messages` | thread owner |
| GET | `/orgs/{org_id}/usage` | member |

A non-member gets `404` (the organisation's existence is not revealed). A member without
the right role gets `403`.

Example answer:

```json
{
  "answer": "The Pro plan costs 50 dollars per month [1].",
  "found": true,
  "citations": [
    {"n": 1, "document_filename": "pricing.pdf", "chunk_index": 0, "document_id": "…", "text": "…"}
  ]
}
```

## Evaluation

`evals/dataset/` holds three fictional policy documents and 15 golden questions, three of
which have no answer in the documents.

```powershell
# against a running server (real models)
uv run python -m evals.run --base-url http://localhost:8000
# or in-process, using .env
uv run python -m evals.run --in-process --min-answer-accuracy 0.8
```

Reports go to `evals/reports/` as JSON and Markdown. The same harness runs in CI with
the offline models as a regression gate.

## Tests and quality

```powershell
uv run ruff check .
uv run mypy
uv run pytest
```

Tests use a fake embedder and a fake extractive LLM, so they need no model download and no
API key. Tests marked for the real models run only when `GROQ_API_KEY` is set in the
environment. CI installs without the `ml` dependency group (no PyTorch), runs ruff, mypy, the
migrations and pytest against a pgvector service container, and builds the Docker image.

## Security measures

- argon2 password hashing. Unknown emails take as long as wrong passwords.
- JWTs must carry `exp` and `sub`. Login locks for 15 minutes after 5 failures per email
  and client.
- File type is checked by content (magic bytes), not just the declared type. Storage paths
  are guarded against path traversal.
- Retrieved text is passed to the LLM as data, with instructions to ignore commands inside it.
- Security headers, a request ID on every response, JSON errors without internals, and CORS
  only for configured origins.

## Known limitations

- The login lockout lives in memory (per process). Use Redis when running several instances.
- Quotas are soft: requests arriving at the same instant can both pass the check.
- No payment provider: plans are changed by an administrator (`organizations.plan`).
- Scanned PDFs (images with no text layer) are marked `failed`. There is no OCR.
