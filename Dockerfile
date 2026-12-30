FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app

# Dependencies first (cached layer): runtime + the ml group (CPU-only torch), no dev tools.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-default-groups --group ml --no-install-project

ENV PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/app/.cache/huggingface \
    STORAGE_DIR=/app/uploads \
    PYTHONUNBUFFERED=1

# Bake the embedding model into the image: no download when a container starts.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5')"

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./

RUN useradd --create-home appuser \
    && mkdir -p /app/uploads \
    && chown -R appuser /app/uploads /app/.cache
USER appuser

EXPOSE 8000
# The API. The same image also runs migrations (alembic upgrade head)
# and the worker (python -m app.worker): see docker-compose.yml.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
