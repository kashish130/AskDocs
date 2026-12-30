from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str  # --admin Used by alembic
    app_database_url: str  # --non superuser Used by the app
    sql_echo: bool = False  # print every SQL statement (noisy; for debugging only)

    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30

    # --- File storage ---
    # local: files go in storage_dir on this machine.
    # s3:    files go in an S3-compatible bucket (e.g. Cloudflare R2), so the API and
    #        the worker can run on different machines and share the same files.
    storage_backend: Literal["local", "s3"] = "local"
    storage_dir: str = "uploads"
    s3_bucket: str = ""
    # R2: https://<ACCOUNT_ID>.r2.cloudflarestorage.com (leave empty for AWS S3 itself)
    s3_endpoint_url: str = ""
    s3_region: str = "auto"  # R2 uses "auto"; AWS needs a real region such as eu-west-1
    # Leave both empty to use boto3's usual lookup (AWS_* variables, an IAM role, ...).
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""

    # --- Model providers: "fake" ones need no download and no API key (used by tests/CI) ---
    # bge:        the model runs inside this process (needs the ml dependency group).
    # cloudflare: the same model, run by Cloudflare Workers AI over HTTPS (no torch here).
    embedding_backend: Literal["bge", "cloudflare", "fake"] = "bge"
    cf_account_id: str = ""
    cf_api_token: str = ""
    llm_backend: Literal["groq", "fake"] = "groq"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    # --- Retrieval ---
    # A chunk counts as relevant if its cosine distance is at most this,
    # or if it matches the question by keywords.
    max_vector_distance: float = 0.5
    history_turns: int = 6  # previous messages sent to the LLM in a conversation

    # --- Ingestion ---
    # inline: process the file inside the upload request.
    # queue:  save it as "queued"; the worker (python -m app.worker) processes it.
    ingest_mode: Literal["inline", "queue"] = "inline"
    ingest_max_attempts: int = 3
    ingest_retry_base_seconds: int = 10
    ingest_lease_seconds: int = 300
    worker_poll_seconds: float = 2.0

    # --- Hardening ---
    cors_origins: list[str] = []
    login_max_failures: int = 5
    login_lockout_seconds: int = 900


settings = Settings()
