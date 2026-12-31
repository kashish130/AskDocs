"""Both stores must behave the same way, so most tests here run twice:
once on LocalStorage (a temp folder) and once on S3Storage (an in-memory fake bucket).

The last tests use botocore's Stubber with a real boto3 client: it checks every call's
name and parameters against the real S3 API description, without any network.
"""

import io
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.config import settings
from app.storage import LocalStorage, S3Storage, Storage, get_storage

pytestmark = pytest.mark.anyio


class FakeS3Client:
    """The three S3 calls S3Storage makes, kept in a dict, failing like real S3."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes) -> dict[str, Any]:
        self.objects[(Bucket, Key)] = Body
        return {}

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if (Bucket, Key) not in self.objects:
            error = {"Error": {"Code": "NoSuchKey", "Message": "The specified key does not exist."}}
            raise ClientError(error, "GetObject")  # type: ignore[arg-type]
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def delete_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        self.objects.pop((Bucket, Key), None)  # S3 does not complain about missing keys
        return {}


@pytest.fixture(params=["local", "s3"])
def storage(request: pytest.FixtureRequest, tmp_path: Path) -> Storage:
    if request.param == "local":
        return LocalStorage(tmp_path)
    return S3Storage(FakeS3Client(), "askdocs")  # type: ignore[arg-type]


# --- The contract: both stores ---


async def test_put_then_get_returns_same_bytes(storage: Storage) -> None:
    await storage.put("org1/doc1", b"hello")

    assert await storage.get("org1/doc1") == b"hello"


async def test_put_overwrites_existing_file(storage: Storage) -> None:
    await storage.put("k", b"old")
    await storage.put("k", b"new")

    assert await storage.get("k") == b"new"


async def test_get_missing_key_raises(storage: Storage) -> None:
    with pytest.raises(FileNotFoundError):
        await storage.get("nope")


async def test_delete_removes_the_file(storage: Storage) -> None:
    await storage.put("k", b"x")
    await storage.delete("k")

    with pytest.raises(FileNotFoundError):
        await storage.get("k")


async def test_delete_missing_key_is_fine(storage: Storage) -> None:
    await storage.delete("never-existed")


@pytest.mark.parametrize("bad_key", ["../escape", "a/../../escape", "/etc/passwd", "", "."])
async def test_bad_keys_are_rejected(storage: Storage, bad_key: str) -> None:
    with pytest.raises(ValueError):
        await storage.put(bad_key, b"x")


# --- LocalStorage only ---


async def test_put_creates_nested_folders(tmp_path: Path) -> None:
    await LocalStorage(tmp_path).put("org1/doc1/file.txt", b"x")

    assert (tmp_path / "org1" / "doc1" / "file.txt").exists()


# --- S3Storage against the real S3 API description (botocore Stubber) ---


@pytest.fixture
def stubbed() -> tuple[S3Storage, Stubber]:
    client = boto3.client(
        "s3",
        endpoint_url="https://example-account.r2.cloudflarestorage.com",
        region_name="auto",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    stubber = Stubber(client)
    stubber.activate()
    return S3Storage(client, "askdocs"), stubber


async def test_s3_calls_use_the_bucket_and_key(stubbed: tuple[S3Storage, Stubber]) -> None:
    store, stubber = stubbed
    stubber.add_response("put_object", {}, {"Bucket": "askdocs", "Key": "org/doc", "Body": b"hi"})
    body = StreamingBody(io.BytesIO(b"hi"), 2)
    stubber.add_response("get_object", {"Body": body}, {"Bucket": "askdocs", "Key": "org/doc"})
    stubber.add_response("delete_object", {}, {"Bucket": "askdocs", "Key": "org/doc"})

    await store.put("org/doc", b"hi")
    assert await store.get("org/doc") == b"hi"
    await store.delete("org/doc")

    stubber.assert_no_pending_responses()


async def test_s3_missing_key_becomes_file_not_found(stubbed: tuple[S3Storage, Stubber]) -> None:
    store, stubber = stubbed
    stubber.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)

    with pytest.raises(FileNotFoundError):
        await store.get("org/missing")


async def test_s3_other_errors_are_not_hidden(stubbed: tuple[S3Storage, Stubber]) -> None:
    store, stubber = stubbed
    stubber.add_client_error("get_object", service_error_code="AccessDenied", http_status_code=403)

    with pytest.raises(ClientError):
        await store.get("org/doc")


# --- Choosing the store from settings ---


def test_settings_choose_s3(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "storage_backend", "s3")
    monkeypatch.setattr(settings, "s3_bucket", "askdocs")
    monkeypatch.setattr(
        settings, "s3_endpoint_url", "https://example-account.r2.cloudflarestorage.com"
    )

    assert isinstance(get_storage(), S3Storage)


def test_s3_without_a_bucket_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "storage_backend", "s3")
    monkeypatch.setattr(settings, "s3_bucket", "")

    with pytest.raises(RuntimeError, match="S3_BUCKET"):
        get_storage()


def test_local_is_the_default() -> None:
    assert isinstance(get_storage(), LocalStorage)
