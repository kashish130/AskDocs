"""Where uploaded files are kept.

Two interchangeable stores share one small interface (the `Storage` Protocol):
- LocalStorage: a folder on this machine (the default; fine for one machine).
- S3Storage: an S3-compatible bucket, such as Cloudflare R2. Use it when the API and
  the worker run on different machines, or the machine's disk is not kept.

Both behave the same way: get() of a missing key raises FileNotFoundError,
delete() of a missing key is fine, and a key that tries to leave its folder
("../x", "/x") raises ValueError.
"""

import asyncio
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


class Storage(Protocol):
    async def put(self, key: str, data: bytes) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path_for(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if path == self.root or not path.is_relative_to(self.root):
            raise ValueError("Invalid storage key")
        return path

    async def put(self, key: str, data: bytes) -> None:
        path = self._path_for(key)
        await asyncio.to_thread(_write_file, path, data)

    async def get(self, key: str) -> bytes:
        path = self._path_for(key)
        return await asyncio.to_thread(path.read_bytes)

    async def delete(self, key: str) -> None:
        path = self._path_for(key)
        await asyncio.to_thread(path.unlink, missing_ok=True)


def _check_key(key: str) -> str:
    """Accept keys like "org-id/doc-id"; refuse the ones LocalStorage refuses.

    A bucket has no real folders, so "../" cannot escape it, but keeping the same
    rules means a key that is valid in one store is valid in the other.
    """
    parts = key.split("/")
    if not key or key.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ValueError("Invalid storage key")
    return key


_MISSING_KEY_CODES = {"NoSuchKey", "404", "NotFound"}


class S3Storage:
    """Files in an S3-compatible bucket.

    boto3 is not async, so each call runs in a worker thread (asyncio.to_thread),
    like LocalStorage's file operations. A boto3 client is safe to share between threads.
    """

    def __init__(self, client: "S3Client", bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    async def put(self, key: str, data: bytes) -> None:
        _check_key(key)
        await asyncio.to_thread(self._client.put_object, Bucket=self._bucket, Key=key, Body=data)

    async def get(self, key: str) -> bytes:
        _check_key(key)
        try:
            return await asyncio.to_thread(self._read, key)
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in _MISSING_KEY_CODES:
                raise FileNotFoundError(key) from e
            raise

    def _read(self, key: str) -> bytes:
        response = self._client.get_object(Bucket=self._bucket, Key=key)
        return response["Body"].read()

    async def delete(self, key: str) -> None:
        _check_key(key)
        # S3 answers "204 No Content" even when the key does not exist.
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=key)


@lru_cache(maxsize=4)
def _s3_client(
    endpoint_url: str, region: str, access_key_id: str, secret_access_key: str
) -> "S3Client":
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url or None,
        region_name=region,
        # None lets boto3 find credentials itself (AWS_* variables, an IAM role, ...).
        aws_access_key_id=access_key_id or None,
        aws_secret_access_key=secret_access_key or None,
        config=Config(
            signature_version="s3v4",
            retries={"max_attempts": 3, "mode": "standard"},
            # Recent boto3 adds checksums to every upload by default; send them only
            # when an operation needs them, as R2's documentation recommends.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def get_storage() -> Storage:
    """Pick the store from settings at call time (tests can switch it)."""
    if settings.storage_backend == "s3":
        if not settings.s3_bucket:
            raise RuntimeError("STORAGE_BACKEND=s3 needs S3_BUCKET in .env")
        client = _s3_client(
            settings.s3_endpoint_url,
            settings.s3_region,
            settings.s3_access_key_id,
            settings.s3_secret_access_key,
        )
        return S3Storage(client, settings.s3_bucket)
    return LocalStorage(Path(settings.storage_dir))
