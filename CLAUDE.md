# AskDocs - project memory for Claude Code

## Who I am working with
Kashish, a QE at NAB in India. Comfortable with Python. A BEGINNER in backend and DevOps.
This is a portfolio project to switch into freelancing or a better company.

## How to work with me (very important)
- Explain every change in simple language with an analogy: what each file and line does, why it exists, how it runs.
- Work in SMALL steps. Never "finish the backend" in one go.
- Before editing, show a short plan and wait for my OK.
- After each step give: "you should see ..." check, 2-3 self-check questions, and a way to break the code on purpose to prove the test can fail.
- Tell me what to study for each step.
- My shell is Windows PowerShell: run ONE command per line, never use `&&`.
- Never read, print or commit `.env` or any secret.

## What AskDocs is
A multi-tenant RAG document Q&A platform with an evaluation harness.
Users belong to organizations. They upload documents (pdf, txt, md, docx), and ask questions.
Answers must come only from their own organization's documents, with citations.
Repo: kashish130/AskDocs. Local path: C:\Users\admin\AskDocs

## Stack
Python 3.12 + uv, FastAPI, PostgreSQL 16 + pgvector (Docker image pgvector/pgvector:pg16),
SQLAlchemy 2.0 async + asyncpg, Alembic, pydantic-settings, argon2-cffi + PyJWT,
pytest + httpx AsyncClient + anyio, Ruff, mypy (strict, no-untyped-def), pre-commit,
Docker Compose, GitHub Actions CI (pgvector service container),
sentence-transformers (embeddings), Groq (LLM).

## Architecture rules already decided
- Shared tables with `organization_id`; `memberships` table (roles owner/member).
- Dependencies in app/permissions.py: get_current_user, get_org_context, require_owner, OrgMember, OrgOwner, TenantDb.
- Non-member gets 404, wrong role gets 403.
- Row-level security (RLS) with `SET LOCAL` per transaction, using a NON-owner DB role `askdocs_app` (owners/superusers bypass RLS).
- Defence in depth: ALWAYS also add an explicit `WHERE organization_id = ...`, not only RLS.
- Storage is a Protocol with LocalStorage; path-traversal guard (resolve() then is_relative_to).
- Routes live under /orgs/{org_id}/... (e.g. POST /orgs/{org_id}/ask, not /ask).

## Gotchas already hit (do not repeat)
- `str(URL)` masks the password as `***`: use `render_as_string(hide_password=False)`.
- URL objects cannot go into subprocess env; env values must be strings.
- `db.refresh()` after `commit()` fails under RLS (SET LOCAL expires).
- A model `default=uuid.uuid4` is applied only at flush, so id is None until then. Generate the id up front.
- `db.add()` never raises IntegrityError; flush/commit does. `rollback()` discards pending objects.
- Role-creating migrations must be idempotent (DO $$ ... IF NOT EXISTS ... $$).
- Windows Smart App Control once blocked uv's python312.dll (exit code -1058471934).
- torch import error WinError 126 (shm.dll): install the Microsoft Visual C++ Redistributable.
- CI needs every required setting (e.g. APP_DATABASE_URL) in the workflow `env:`; docker-compose api service needs it too (host `db`).
- Use CPU-only PyTorch for Docker/CI.
- Postgres `now()` is frozen for the whole transaction: rows inserted together get the same time.
  Use `clock_timestamp()` when order inside one transaction matters (messages).
- SECURITY DEFINER functions skip FORCE'd RLS only if the owner is superuser or BYPASSRLS.
- In async SQLAlchemy, reading an expired attribute lazy-loads and fails: use
  `__mapper_args__ = {"eager_defaults": True}` to get server defaults at flush.
- Workers AI bge models default to MEAN pooling; the original model uses CLS. Always send
  `"pooling": "cls"`, or Cloudflare vectors won't match the locally made ones.
- Next.js rewrite proxy defaults: 10 MB body limit and a short timeout. Raised in
  frontend/next.config.ts (`proxyClientMaxBodySize`, `proxyTimeout`).

## Current status (backend complete, Dec 2026; branch `complete-backend`, not merged yet)
DONE: everything below, with tests (122 passing; ruff + mypy clean):
- Docker + Postgres/pgvector, 11 Alembic migrations, auth (argon2 + JWT, login lockout),
  orgs + memberships + roles, documents upload/list/get/chunks/delete, extraction + chunking.
- Explicit organization_id filters everywhere + RLS forced on every tenant table
  (test_rls_policies.py checks the catalog; test_cross_org.py checks both layers).
- Pluggable models: EMBEDDING_BACKEND=bge|fake, LLM_BACKEND=groq|fake. Tests force fakes in
  conftest; `real_models` fixture for the Groq tests. torch is in the `ml` dependency group,
  CPU-only index; CI uses `uv sync --no-group ml`.
- Hybrid search (pgvector + tsvector, RRF) and /ask answers with [n] citations, found flag,
  "not found" without calling the LLM when nothing is relevant.
- Conversations (private per user), usage_events + plans (429 per-minute, 402 quotas),
  GET /orgs/{org_id}/usage.
- Worker: INGEST_MODE=queue, `python -m app.worker`; claim_document_job() SECURITY DEFINER
  + SKIP LOCKED; retries with back-off.
- Eval harness: evals/ (golden set, `python -m evals.run`), also runs in pytest.
- docker-compose: db, migrate, api, worker.
- Frontend (branch `frontend`): Next.js app in frontend/, proxies /api/* to the backend.
- Cloud backends (branch `cloud-backends`): EMBEDDING_BACKEND=cloudflare (Workers AI,
  CF_ACCOUNT_ID/CF_API_TOKEN), STORAGE_BACKEND=s3 (boto3, R2), Docker
  `--build-arg INSTALL_ML=false` slim image (~480 MB, needs EMBEDDING_BACKEND=cloudflare).

NEXT (one at a time): review/merge the branch, run the eval with real models and tune
MAX_VECTOR_DISTANCE, frontend, real deployment, case study.

## Daily routine
One DSA problem in Python (separate repo dsa-practice, arrays first), then a project block.
