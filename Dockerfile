FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app

# true  (default): full image, CPU-only torch + the embedding model built in (about 2.5 GB).
#                  Works with EMBEDDING_BACKEND=bge.
# false: slim image without torch or the model. Embeddings must come from elsewhere:
#        run it with EMBEDDING_BACKEND=cloudflare (or fake).
#   docker build --build-arg INSTALL_ML=false -t askdocs:slim .
ARG INSTALL_ML=true

# Dependencies first (cached layer): runtime (+ the ml group in the full image), no dev tools.
COPY pyproject.toml uv.lock ./
RUN if [ "$INSTALL_ML" = "true" ]; then \
        uv sync --frozen --no-default-groups --group ml --no-install-project; \
    else \
        uv sync --frozen --no-default-groups --no-install-project; \
    fi

ENV PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/app/.cache/huggingface \
    STORAGE_DIR=/app/uploads \
    PYTHONUNBUFFERED=1

# Full image only: bake the embedding model in, so a container needs no download at start.
RUN mkdir -p /app/.cache/huggingface \
    && if [ "$INSTALL_ML" = "true" ]; then \
        python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5')"; \
    fi

# From here on, use only the model already on disk: a running container never calls
# huggingface.co (without this, a container with no internet retries it for about a minute).
ENV HF_HUB_OFFLINE=1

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
