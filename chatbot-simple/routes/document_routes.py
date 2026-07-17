from __future__ import annotations

import re

from flask import Blueprint, current_app, jsonify, request, send_file

from services.auth import login_required
from services.database import db_session
from services.http import error_response
from services.rag.document_service import (
    create_document_with_chunks,
    cleanup_document_source_file,
    delete_document,
    document_preview_url,
    document_url,
    get_document_metadata,
    list_documents_by_user,
    serialize_document,
)
from services.rag.embedding_service import EmbeddingError, EmbeddingService
from services.rag.vector_store import search_relevant_chunks
from services.security import client_ip, csrf_protect, rate_limit
from services.storage_safety import (
    StorageQuotaError,
    finalize_document_quota_reservation,
    release_document_quota_reservation,
    reserve_document_quota,
    safe_local_path,
)
from services.storage_safety import storage_quota_payload, sync_user_storage_usage
from services.uploads import (
    UploadError,
    extension_for,
    process_uploaded_document_payload,
    read_uploaded_file,
    validate_pdf_for_inline_preview,
)

from .common import db_user


EMBEDDING_ERROR_MESSAGE = "Document embedding is temporarily unavailable. Please try again later."
DOCUMENT_ID_RE = re.compile(r"^doc-[A-Za-z0-9][A-Za-z0-9-]{0,75}$")


def preview_error_response(status_code, code, message):
    response, status_code = error_response(status_code, code, message)
    response.headers["X-Document-Preview-Error-Code"] = code
    response.headers["X-Document-Preview-Error-Message"] = message
    return response, status_code


def embedding_error_response(error):
    current_app.logger.warning(
        "Document embedding failed",
        extra={"error_category": type(error).__name__},
    )
    return error_response(502, "embedding_failed", EMBEDDING_ERROR_MESSAGE)


def chunk_preview(text, max_length=500):
    text = str(text or "").strip()

    if len(text) <= max_length:
        return text

    return text[: max_length - 3].rstrip() + "..."


def serialize_search_result(item):
    chunk = item["chunk"]
    document = item["document"]

    return {
        "documentId": document.id,
        "filename": document.filename,
        "pageNumber": chunk.page_number,
        "page_number": chunk.page_number,
        "chunkIndex": chunk.chunk_index,
        "chunk_index": chunk.chunk_index,
        "sectionTitle": chunk.section_title,
        "section_title": chunk.section_title,
        "startChar": chunk.start_char,
        "start_char": chunk.start_char,
        "endChar": chunk.end_char,
        "end_char": chunk.end_char,
        "sourceExcerpt": chunk.source_excerpt,
        "source_excerpt": chunk.source_excerpt,
        "url": document_url(document, chunk.page_number),
        "previewUrl": document_preview_url(document, chunk.page_number),
        "preview_url": document_preview_url(document, chunk.page_number),
        "score": item["score"],
        "preview": chunk_preview(chunk.content),
    }


def create_document_blueprint(deps):
    bp = Blueprint("document_routes", __name__)

    @bp.post("/api/documents/upload")
    @login_required
    @csrf_protect
    @rate_limit("upload")
    def upload_document():
        if not deps.settings.rag_enabled:
            return error_response(503, "rag_disabled", "Document RAG is disabled.")

        if "file" not in request.files:
            return error_response(400, "missing_file", "Upload a file.")

        db = db_session()
        user = db_user(db)
        reservation = None
        document = None

        try:
            # Read and verify bytes before admission, but do not invoke a PDF or
            # DOCX parser until the user has a durable quota reservation.
            raw_upload = read_uploaded_file(request.files["file"], deps.settings)
            if raw_upload["kind"] == "image":
                raise UploadError("Images are not supported for document RAG search.", code="unsupported_document")
            reservation = reserve_document_quota(db, user.id, deps.settings, raw_upload["size"])
            db.commit()
            uploaded = process_uploaded_document_payload(raw_upload, deps.settings)
            document, chunks = create_document_with_chunks(
                db,
                user.id,
                uploaded["filename"],
                uploaded["mime_type"],
                uploaded["pages"],
                deps.settings,
                source_bytes=uploaded.get("raw"),
            )
            finalize_document_quota_reservation(db, user.id, deps.settings, reservation)
            storage = storage_quota_payload(db, user, deps.settings)
            db.commit()
            return jsonify({
                "document": serialize_document(document, len(chunks)),
                "chunkCount": len(chunks),
                "chunk_count": len(chunks),
                "storage": storage,
            })
        except UploadError as error:
            db.rollback()
            cleanup_document_source_file(document, deps.settings)
            if reservation and not reservation.released:
                release_document_quota_reservation(db, reservation)
                db.commit()
            current_app.logger.warning("Document upload failed", extra={"code": error.code, "ip": client_ip()})
            return error_response(error.status_code, error.code, str(error))
        except StorageQuotaError as error:
            db.rollback()
            cleanup_document_source_file(document, deps.settings)
            if reservation and not reservation.released:
                release_document_quota_reservation(db, reservation)
                db.commit()
            return error_response(403, "upload_quota_exceeded", str(error))
        except EmbeddingError as error:
            db.rollback()
            cleanup_document_source_file(document, deps.settings)
            if reservation and not reservation.released:
                release_document_quota_reservation(db, reservation)
                db.commit()
            return embedding_error_response(error)
        except ValueError as error:
            db.rollback()
            cleanup_document_source_file(document, deps.settings)
            if reservation and not reservation.released:
                release_document_quota_reservation(db, reservation)
                db.commit()
            return error_response(422, "invalid_document", str(error))

    @bp.get("/api/documents")
    @login_required
    @rate_limit("documents")
    def list_documents():
        db = db_session()
        user = db_user(db)
        storage = storage_quota_payload(db, user, deps.settings)
        db.commit()
        return jsonify({
            "documents": list_documents_by_user(db, user.id, deps.settings),
            "storage": storage,
        })

    @bp.get("/api/storage/quota")
    @login_required
    @rate_limit("documents")
    def storage_quota():
        db = db_session()
        user = db_user(db)
        payload = storage_quota_payload(db, user, deps.settings)
        db.commit()
        return jsonify({"storage": payload})

    @bp.get("/api/documents/<document_id>/content")
    @login_required
    @rate_limit("documents")
    def document_content(document_id):
        db = db_session()
        user = db_user(db)
        document = get_document_metadata(db, user.id, document_id)

        if not document or not document.storage_path:
            return error_response(404, "not_found", "Document source file was not found.")

        path = safe_local_path(document.storage_path, deps.settings)

        if not path or not path.exists():
            return error_response(404, "not_found", "Document source file is unavailable.")

        return send_file(
            path,
            mimetype=document.mime_type,
            as_attachment=True,
            download_name=document.filename,
            max_age=300,
        ), 200, {"X-Content-Type-Options": "nosniff"}

    @bp.get("/api/documents/<document_id>/preview")
    @login_required
    @rate_limit("documents")
    def document_preview(document_id):
        document_id = str(document_id or "").strip()
        if not DOCUMENT_ID_RE.fullmatch(document_id):
            return preview_error_response(400, "invalid_document_id", "Document ID is invalid.")
        if request.args:
            return preview_error_response(
                400,
                "invalid_preview_query",
                "PDF preview does not accept query parameters; use a #page=N browser fragment.",
            )

        db = db_session()
        user = db_user(db)
        document = get_document_metadata(db, user.id, document_id)

        if not document:
            return preview_error_response(404, "document_not_found", "Document was not found.")
        if not document.storage_path:
            return preview_error_response(404, "preview_source_missing", "Document source file is unavailable.")

        if str(document.mime_type or "").lower() != "application/pdf":
            return preview_error_response(422, "preview_not_pdf", "Only PDF documents can be previewed inline.")
        if extension_for(document.filename) != "pdf":
            return preview_error_response(
                422,
                "preview_filename_mismatch",
                "Document filename does not identify a PDF file.",
            )

        path = safe_local_path(document.storage_path, deps.settings)

        if not path:
            return preview_error_response(422, "preview_source_invalid", "Document source location is invalid.")
        if not path.is_file():
            return preview_error_response(404, "preview_source_missing", "Document source file is unavailable.")

        try:
            validate_pdf_for_inline_preview(path.read_bytes(), deps.settings)
        except OSError:
            return preview_error_response(503, "preview_source_unreadable", "Document source file cannot be read.")
        except UploadError as error:
            return preview_error_response(error.status_code, error.code, str(error))

        response = send_file(
            path,
            mimetype="application/pdf",
            as_attachment=False,
            download_name=document.filename,
            max_age=300,
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.cache_control.private = True
        response.cache_control.public = False
        return response

    @bp.delete("/api/documents/<document_id>")
    @login_required
    @csrf_protect
    @rate_limit("documents")
    def delete_user_document(document_id):
        db = db_session()
        user = db_user(db)

        if not delete_document(db, user.id, document_id, deps.settings):
            db.rollback()
            return error_response(404, "not_found", "Document was not found.")

        sync_user_storage_usage(db, user, deps.settings)
        storage = storage_quota_payload(db, user, deps.settings)
        db.commit()
        return jsonify({"ok": True, "storage": storage})

    @bp.post("/api/documents/search")
    @login_required
    @csrf_protect
    @rate_limit("documents")
    def search_documents():
        if not deps.settings.rag_enabled:
            return jsonify({"chunks": [], "results": []})

        data = request.get_json(silent=True) or {}
        query = str(data.get("query") or "").strip()

        if not query:
            return error_response(422, "invalid_query", "Search query is required.")

        try:
            top_k = max(1, min(int(data.get("top_k") or data.get("topK") or deps.settings.rag_top_k), 20))
        except (TypeError, ValueError):
            top_k = deps.settings.rag_top_k

        db = db_session()
        user = db_user(db)

        try:
            embedding_service = EmbeddingService.from_settings(deps.settings)
            query_embedding = embedding_service.create_embedding(query)
            results = search_relevant_chunks(
                db,
                user.id,
                query_embedding,
                top_k,
                query_text=query,
                retrieval_mode=getattr(deps.settings, "rag_retrieval_mode", "vector"),
                candidate_k=getattr(deps.settings, "rag_candidate_k", top_k),
                semantic_weight=getattr(deps.settings, "rag_hybrid_semantic_weight", 0.65),
                min_relevance_score=getattr(deps.settings, "rag_min_relevance_score", 0.0),
            )
            serialized = [serialize_search_result(item) for item in results]
            return jsonify({"chunks": serialized, "results": serialized})
        except EmbeddingError as error:
            return embedding_error_response(error)

    return bp
