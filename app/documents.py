import hashlib
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db
from app.ingest import ingest_document
from app.models import Document, DocumentChunk
from app.permissions import OrgContext, OrgMember, TenantDb
from app.storage import Storage, get_storage
from app.usage import enforce_document_limit, record_upload

router = APIRouter(prefix="/orgs/{org_id}/documents", tags=["documents"])
Dbsession = Annotated[AsyncSession, Depends(get_db)]
StorageDep = Annotated[Storage, Depends(get_storage)]

ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "text/plain",
    "text/markdown",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
# The first bytes of a file reveal its real type, whatever the client claims.
MAGIC_BYTES = {"application/pdf": b"%PDF-", DOCX: b"PK\x03\x04"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25MB
CHUNK_SIZE = 64 * 1024  # 64KB


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    filename: str
    content_type: str
    size_bytes: int
    content_hash: str
    error: str | None = None


class ChunkOut(BaseModel):
    chunk_index: int
    text: str


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DocumentOut)
async def upload_document(
    ctx: OrgMember,
    file: Annotated[UploadFile, File(...)],
    db: TenantDb,
    storage: StorageDep,
) -> Document:
    # --- 1. Validate declared content type ---
    content_type = file.content_type
    if content_type is None or content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Unsupported file type: {content_type}",
        )

    await enforce_document_limit(db, ctx)

    # --- 2. Read in blocks: enforce size limit, hash, keep the bytes ---
    hasher = hashlib.sha256()
    parts: list[bytes] = []
    size_bytes = 0
    while block := await file.read(CHUNK_SIZE):
        size_bytes += len(block)
        if size_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"File exceeds maximum size of {MAX_UPLOAD_BYTES} bytes",
            )
        hasher.update(block)
        parts.append(block)
    data = b"".join(parts)
    content_hash = hasher.hexdigest()
    magic = MAGIC_BYTES.get(content_type)
    if magic is not None and not data.startswith(magic):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Unsupported file type: the file content is not {content_type}",
        )

    # --- 3. Decide the id first, then store the file ---
    document_id = uuid.uuid4()
    storage_key = f"{ctx.org.id}/{document_id.hex}"
    await storage.put(storage_key, data)

    # --- 4. Insert the row now, so a duplicate is caught at this line ---
    document = Document(
        id=document_id,
        organization_id=ctx.org.id,
        uploaded_by=ctx.user.id,
        filename=(file.filename or "untitled")[:255],
        storage_key=storage_key,
        content_type=content_type,
        size_bytes=size_bytes,
        content_hash=content_hash,
        status="queued",
    )
    db.add(document)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        await storage.delete(storage_key)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This document has already been uploaded",
        ) from None
    record_upload(db, ctx)

    # --- 5. Process now (inline), or leave it "queued" for the background worker ---
    # --- 6. One commit saves everything together; on any error, remove the file ---
    try:
        if settings.ingest_mode == "inline":
            await ingest_document(db, document, data)
        await db.commit()
    except Exception:
        await storage.delete(storage_key)
        raise
    return document


@router.get("", response_model=list[DocumentOut])
async def list_documents(ctx: OrgMember, db: TenantDb) -> list[Document]:
    result = await db.execute(
        select(Document)
        .where(Document.organization_id == ctx.org.id)
        .order_by(Document.created_at.desc())
    )
    return list(result.scalars().all())


async def _get_org_document(
    db: AsyncSession, org_id: uuid.UUID, document_id: uuid.UUID
) -> Document:
    """Load a document of this organization, or 404 (also for other orgs' documents)."""
    document = await db.scalar(
        select(Document).where(Document.id == document_id, Document.organization_id == org_id)
    )
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return document


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: uuid.UUID,
    ctx: OrgMember,
    db: TenantDb,
) -> Document:
    return await _get_org_document(db, ctx.org.id, document_id)


@router.get("/{document_id}/chunks", response_model=list[ChunkOut])
async def list_document_chunks(
    document_id: uuid.UUID,
    ctx: OrgMember,
    db: TenantDb,
) -> list[ChunkOut]:
    await _get_org_document(db, ctx.org.id, document_id)
    result = await db.execute(
        select(DocumentChunk)
        .where(
            DocumentChunk.document_id == document_id,
            DocumentChunk.organization_id == ctx.org.id,
        )
        .order_by(DocumentChunk.chunk_index.asc())
    )
    return [
        ChunkOut(chunk_index=chunk.chunk_index, text=chunk.text) for chunk in result.scalars().all()
    ]


def _may_delete(ctx: OrgContext, document: Document) -> bool:
    return ctx.role == "owner" or document.uploaded_by == ctx.user.id


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    ctx: OrgMember,
    db: TenantDb,
    storage: StorageDep,
) -> Response:
    """Owners may delete any document; members only the ones they uploaded."""
    document = await _get_org_document(db, ctx.org.id, document_id)
    if not _may_delete(ctx, document):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the uploader or an owner may delete")
    storage_key = document.storage_key
    # Chunks go with it (ON DELETE CASCADE).
    await db.execute(
        delete(Document).where(Document.id == document.id, Document.organization_id == ctx.org.id)
    )
    await db.commit()
    # Remove the file only after the row is gone: a failed commit must not lose the file.
    await storage.delete(storage_key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
