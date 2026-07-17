from flask import Blueprint, jsonify, send_file, request

from services.auth import login_required
from services.database import db_session
from services.http import error_response
from services.persistence import get_attachment_for_user
from services.rag.document_service import cleanup_document_source_file, create_document_with_chunks, serialize_document
from services.rag.embedding_service import EmbeddingError
from services.security import client_ip, csrf_protect, rate_limit
from services.storage_safety import (
    StorageQuotaError,
    finalize_document_quota_reservation,
    release_document_quota_reservation,
    reserve_document_quota,
    safe_local_path,
)
from services.uploads import UploadError, process_uploaded_payload, read_uploaded_file

from .common import db_user


def create_upload_blueprint(deps):
    bp = Blueprint("upload_routes", __name__)

    @bp.post("/api/uploads")
    @login_required
    @csrf_protect
    @rate_limit("upload")
    def upload_file():
        from flask import current_app

        if "file" not in request.files:
            return error_response(400, "missing_file", "Upload a file.")

        try:
            raw_upload = read_uploaded_file(request.files["file"], deps.settings)
        except UploadError as error:
            current_app.logger.warning("Upload failed", extra={"code": error.code, "ip": client_ip()})
            return error_response(error.status_code, error.code, str(error))

        reservation = None
        document = None
        if deps.settings.rag_enabled and raw_upload.get("kind") == "text":
            db = db_session()
            user = db_user(db)

            try:
                reservation = reserve_document_quota(db, user.id, deps.settings, raw_upload["size"])
                db.commit()
                attachment = process_uploaded_payload(raw_upload, deps.settings)
                source_bytes = attachment.pop("_source_bytes", None)
                pages = attachment.pop("_pages", None)
                document, chunks = create_document_with_chunks(
                    db,
                    user.id,
                    attachment["name"],
                    attachment["mime_type"],
                    pages or attachment.get("content", ""),
                    deps.settings,
                    source_bytes=source_bytes,
                )
                finalize_document_quota_reservation(db, user.id, deps.settings, reservation)
                db.commit()
                attachment["documentId"] = document.id
                attachment["document_id"] = document.id
                attachment["document"] = serialize_document(document, len(chunks))
            except StorageQuotaError as error:
                db.rollback()
                cleanup_document_source_file(document, deps.settings)
                if reservation and not reservation.released:
                    release_document_quota_reservation(db, reservation)
                    db.commit()
                return error_response(403, "upload_quota_exceeded", str(error))
            except UploadError as error:
                db.rollback()
                cleanup_document_source_file(document, deps.settings)
                if reservation and not reservation.released:
                    release_document_quota_reservation(db, reservation)
                    db.commit()
                return error_response(error.status_code, error.code, str(error))
            except (EmbeddingError, ValueError) as error:
                db.rollback()
                cleanup_document_source_file(document, deps.settings)
                if reservation and not reservation.released:
                    release_document_quota_reservation(db, reservation)
                    db.commit()
                current_app.logger.warning("Legacy upload RAG indexing failed", extra={"error_category": type(error).__name__})
                return error_response(502 if isinstance(error, EmbeddingError) else 422, "embedding_failed" if isinstance(error, EmbeddingError) else "invalid_document", "Document indexing could not be completed. Please try again.")
        else:
            try:
                attachment = process_uploaded_payload(raw_upload, deps.settings)
            except UploadError as error:
                current_app.logger.warning("Upload failed", extra={"code": error.code, "ip": client_ip()})
                return error_response(error.status_code, error.code, str(error))

        return jsonify({"attachment": attachment})

    @bp.get("/api/attachments/<attachment_id>/content")
    @login_required
    @rate_limit("api")
    def attachment_content(attachment_id):
        db = db_session()
        user = db_user(db)
        attachment = get_attachment_for_user(db, user.id, attachment_id)

        if not attachment or attachment.kind != "image":
            return error_response(404, "not_found", "Attachment was not found.")

        path = safe_local_path(attachment.storage_path, deps.settings)

        if not path or not path.exists():
            return error_response(404, "not_found", "Attachment content is unavailable.")

        response = send_file(
            path,
            mimetype=attachment.mime_type,
            as_attachment=True,
            download_name=attachment.name,
            max_age=300,
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return bp
