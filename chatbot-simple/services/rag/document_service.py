from __future__ import annotations

import logging
import math
import re
from time import monotonic
from pathlib import Path

from flask import current_app
from sqlalchemy import and_, func, select
from sqlalchemy.orm import selectinload

from services.database import Document, DocumentChunk, new_id, utc_now
from services.persistence import safe_user_path, timestamp_ms
from services.rag.chunking import chunk_text
from services.rag.embedding_service import EmbeddingService
from services.rag.vector_store import insert_chunk_embeddings
from services.storage_safety import delete_local_file, local_file_size
from services.uploads import extension_for


logger = logging.getLogger(__name__)
TOKEN_RE = re.compile(r"[\w\u00C0-\u1EF9]+", re.UNICODE)


def serialize_document(document, chunk_count=None, settings=None):
    if chunk_count is None:
        chunk_count = len(getattr(document, "chunks", []) or [])

    size = int(getattr(document, "size", 0) or 0)

    if size <= 0 and settings is not None:
        size = local_file_size(getattr(document, "storage_path", ""), settings)

    return {
        "id": document.id,
        "userId": document.user_id,
        "filename": document.filename,
        "mimeType": document.mime_type,
        "mime_type": document.mime_type,
        "size": size,
        "chunkCount": int(chunk_count or 0),
        "url": document_url(document),
        "previewUrl": document_preview_url(document),
        "preview_url": document_preview_url(document),
        "createdAt": timestamp_ms(document.created_at),
        "lastUsedAt": timestamp_ms(document.last_used_at) if getattr(document, "last_used_at", None) else None,
    }


def create_document(db, user_id, filename, mime_type, size=0):
    document = Document(
        id=new_id("doc"),
        user_id=user_id,
        filename=str(filename or "document")[:180],
        mime_type=str(mime_type or "application/octet-stream")[:120],
        size=max(0, int(size or 0)),
        created_at=utc_now(),
    )
    db.add(document)
    db.flush()
    return document


def document_url(document, page_number=None):
    if not getattr(document, "storage_path", ""):
        return ""

    url = f"/api/documents/{document.id}/content"

    if page_number and str(document.mime_type or "").lower() == "application/pdf":
        url += f"#page={int(page_number)}"

    return url


def document_preview_url(document, page_number=None):
    """Return the authenticated inline-preview URL for a stored PDF source."""
    if not getattr(document, "storage_path", ""):
        return ""

    if str(getattr(document, "mime_type", "") or "").lower() != "application/pdf":
        return ""

    url = f"/api/documents/{document.id}/preview"

    if page_number:
        url += f"#page={int(page_number)}"

    return url


def save_document_source_file(settings, user_id, document, raw):
    if not raw:
        return ""

    directory = Path(settings.upload_storage_dir) / safe_user_path(user_id) / "documents"
    directory.mkdir(parents=True, exist_ok=True)
    extension = extension_for(document.filename)
    suffix = f".{extension}" if extension else ""
    path = directory / f"{document.id}{suffix}"
    temporary_path = path.with_suffix(path.suffix + ".part")
    try:
        temporary_path.write_bytes(raw)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            delete_local_file(temporary_path, settings)
    document.storage_path = str(path)
    document.size = len(raw)
    return document.storage_path


def cleanup_document_source_file(document, settings):
    """Best-effort, idempotent compensation for a failed ingestion."""
    if not document:
        return
    try:
        delete_local_file(getattr(document, "storage_path", ""), settings)
    except OSError:
        logger.warning("Document source cleanup failed", extra={"document_id": getattr(document, "id", "")})


def _limit(settings, name, default):
    return max(1, int(getattr(settings, name, default) or default))


def _embedding_token_estimate(text):
    value = str(text or "")
    return max(math.ceil(len(value) / 4), len(TOKEN_RE.findall(value)))


def _check_deadline(started_at, settings):
    if monotonic() - started_at > _limit(settings, "rag_ingestion_timeout_seconds", 120):
        raise ValueError("Document processing exceeded the configured time limit.")


def get_document(db, user_id, document_id):
    document_id = str(document_id or "").strip()

    if not document_id:
        return None

    return db.scalar(
        select(Document)
        .options(selectinload(Document.chunks))
        .where(and_(Document.id == document_id, Document.user_id == user_id))
    )


def get_document_metadata(db, user_id, document_id):
    return get_document(db, user_id, document_id)


def list_documents_by_user(db, user_id, settings=None):
    count_stmt = (
        select(Document.id, func.count(DocumentChunk.id).label("chunk_count"))
        .outerjoin(DocumentChunk)
        .where(Document.user_id == user_id)
        .group_by(Document.id)
        .subquery()
    )
    stmt = (
        select(Document, count_stmt.c.chunk_count)
        .join(count_stmt, count_stmt.c.id == Document.id)
        .where(Document.user_id == user_id)
        .order_by(Document.created_at.desc(), Document.id.desc())
    )

    return [
        serialize_document(document, chunk_count, settings=settings)
        for document, chunk_count in db.execute(stmt).all()
    ]


def delete_document(db, user_id, document_id, settings=None):
    document = get_document(db, user_id, document_id)

    if not document:
        return False

    delete_local_file(document.storage_path, settings or current_app.config["APP_SETTINGS"])
    db.delete(document)
    return True


def create_document_with_chunks(db, user_id, filename, mime_type, pages, settings, source_bytes=None):
    document = None
    started_at = monotonic()
    try:
        normalized_pages = pages if isinstance(pages, list) else [{"content": str(pages or ""), "page_number": None}]
        max_pages = _limit(settings, "rag_max_document_pages", 500)
        if len(normalized_pages) > max_pages:
            raise ValueError("Document has too many pages to process.")
        extracted_text_length = sum(len(str(page.get("content") or "")) for page in normalized_pages if isinstance(page, dict))
        if extracted_text_length > _limit(settings, "rag_max_extracted_characters", 1_000_000):
            raise ValueError("Extracted document text exceeds the processing limit.")
        _check_deadline(started_at, settings)

        document = create_document(db, user_id, filename, mime_type, len(source_bytes or b""))
        save_document_source_file(settings, user_id, document, source_bytes)
        chunks = chunk_text(
            normalized_pages,
            chunk_size_chars=getattr(settings, "rag_chunk_size_chars", 1500),
            overlap_chars=getattr(settings, "rag_chunk_overlap_chars", 250),
        )
        if len(chunks) > _limit(settings, "rag_max_chunks_per_document", 1_000):
            raise ValueError("Document creates too many searchable chunks.")
        if not chunks:
            raise ValueError("No readable document chunks were created.")

        embedding_tokens = sum(_embedding_token_estimate(chunk["content"]) for chunk in chunks)
        if embedding_tokens > _limit(settings, "rag_max_embedding_input_tokens", 250_000):
            raise ValueError("Document exceeds the embedding input limit.")
        _check_deadline(started_at, settings)

        embedding_service = EmbeddingService.from_settings(settings)
        embeddings = embedding_service.create_embeddings(
            [chunk["content"] for chunk in chunks],
            batch_size=getattr(settings, "rag_embedding_batch_size", 32),
        )
        _check_deadline(started_at, settings)
        insert_chunk_embeddings(
            db,
            document.id,
            chunks,
            embeddings,
            expected_dimensions=getattr(settings, "embedding_dimensions", None),
        )
        db.flush()
        logger.info(
            "RAG ingestion complete",
            extra={"document_id": document.id, "extracted_text_length": extracted_text_length, "chunks": len(chunks)},
        )
        return document, chunks
    except Exception:
        cleanup_document_source_file(document, settings)
        raise
