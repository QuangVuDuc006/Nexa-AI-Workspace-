from __future__ import annotations

import base64
import io
import time
import zipfile
from io import BytesIO
from pathlib import Path

from werkzeug.utils import secure_filename


# This is deliberately the single source of truth for accepted upload types.
# Request headers and filenames are only metadata; the bytes decide the MIME type.
FILE_TYPE_ALLOWLIST = {
    "pdf": {"mime_type": "application/pdf", "kind": "text", "extensions": {"pdf"}},
    "docx": {
        "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "kind": "text",
        "extensions": {"docx"},
    },
    "text": {"mime_type": "text/plain", "kind": "text", "extensions": {"txt"}},
    "markdown": {"mime_type": "text/markdown", "kind": "text", "extensions": {"md"}},
    "png": {"mime_type": "image/png", "kind": "image", "extensions": {"png"}},
    "jpeg": {"mime_type": "image/jpeg", "kind": "image", "extensions": {"jpg", "jpeg"}},
    "webp": {"mime_type": "image/webp", "kind": "image", "extensions": {"webp"}},
    "gif": {"mime_type": "image/gif", "kind": "image", "extensions": {"gif"}},
}
IMAGE_MIME_TYPES = {spec["mime_type"] for spec in FILE_TYPE_ALLOWLIST.values() if spec["kind"] == "image"}
TEXT_MIME_TYPES = {"text/plain", "text/markdown"}
TEXT_EXTENSIONS = {"txt", "md"}
DOCUMENT_EXTENSIONS = {"pdf", "docx"}
IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
UNSAFE_PDF_ACTION_TYPES = {
    "/GoToE",
    "/GoToR",
    "/ImportData",
    "/JavaScript",
    "/Launch",
    "/Rendition",
    "/RichMediaExecute",
    "/SubmitForm",
}
SAFE_AUTOMATIC_PDF_ACTION_TYPES = {"/GoTo", "/Named"}
UNSAFE_PDF_ANNOTATION_TYPES = {"/FileAttachment", "/RichMedia", "/Screen"}
MAX_PDF_ACTION_DEPTH = 32
MAX_PDF_FORM_FIELDS = 10_000


class UploadError(ValueError):
    def __init__(self, message, status_code=422, code="unsupported_file"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class PdfValidationError(ValueError):
    def __init__(self, reason, message, status_code=422):
        super().__init__(message)
        self.reason = reason
        self.status_code = status_code


def _rag_limit(settings, name, default):
    return max(1, int(getattr(settings, name, default) or default))


def _check_ingestion_deadline(started_at, settings):
    if time.monotonic() - started_at > _rag_limit(settings, "rag_ingestion_timeout_seconds", 120):
        raise UploadError(
            "Document processing took too long. Please upload a smaller document.",
            status_code=413,
            code="document_processing_timeout",
        )


def _validate_page_and_text_limits(pages, settings, started_at):
    max_pages = _rag_limit(settings, "rag_max_document_pages", 500)
    max_characters = _rag_limit(settings, "rag_max_extracted_characters", 1_000_000)
    if len(pages) > max_pages:
        raise UploadError(
            "Document has too many pages to process.",
            status_code=413,
            code="document_page_limit_exceeded",
        )

    total = 0
    result = []
    for page in pages:
        _check_ingestion_deadline(started_at, settings)
        content = str(page.get("content") or "").strip()
        if not content:
            continue
        total += len(content)
        if total > max_characters:
            raise UploadError(
                "Extracted document text exceeds the processing limit.",
                status_code=413,
                code="extracted_text_limit_exceeded",
            )
        result.append({"content": content, "page_number": page.get("page_number")})
    return result


def extension_for(filename):
    return Path(filename or "").suffix.removeprefix(".").lower()


def sanitize_filename(filename):
    sanitized = secure_filename(filename or "attachment") or "attachment"
    suffix = Path(sanitized).suffix
    if len(sanitized) <= 160:
        return sanitized
    if len(suffix) >= 160:
        return sanitized[:160]
    return sanitized[: 160 - len(suffix)] + suffix


def _is_binary_text(data):
    if b"\x00" in data:
        return True
    if not data:
        return False
    control_bytes = sum(byte < 9 or 13 < byte < 32 for byte in data)
    return control_bytes / len(data) > 0.02


def _validate_utf8_text(data):
    if _is_binary_text(data):
        raise UploadError("Text uploads must not contain binary data.", code="invalid_file_content")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise UploadError("Text uploads must use UTF-8 encoding.", code="invalid_file_content") from error


def _is_valid_docx(data, settings=None):
    if not data.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            # Inspect archive metadata without decompressing every member. The
            # parser still validates actual XML content after quota admission.
            if len(entries) > 2_000:
                return False
            total_uncompressed = sum(max(0, int(entry.file_size or 0)) for entry in entries)
            max_uncompressed = max(len(data) * 20, _rag_limit(settings, "rag_max_extracted_characters", 1_000_000) * 4)
            if total_uncompressed > max_uncompressed:
                return False
            names = {entry.filename for entry in entries}
            return "[Content_Types].xml" in names and "word/document.xml" in names
    except (OSError, zipfile.BadZipFile):
        return False


def detect_file_type(data, extension, settings=None):
    """Return a server-verified type key, never trusting request MIME metadata."""
    extension = str(extension or "").lower()
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return "docx" if _is_valid_docx(data, settings) else "invalid_docx"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if extension in TEXT_EXTENSIONS:
        _validate_utf8_text(data)
        return "markdown" if extension == "md" else "text"
    return ""


def validate_image_bytes(data):
    detected = detect_file_type(data, "")
    spec = FILE_TYPE_ALLOWLIST.get(detected)
    if not spec or spec["kind"] != "image":
        raise UploadError("Image content is not a supported image format.", code="invalid_file_content")
    return spec["mime_type"]


def _resolve_pdf_object(value):
    from pypdf.generic import IndirectObject

    for _depth in range(MAX_PDF_ACTION_DEPTH):
        if not isinstance(value, IndirectObject):
            return value
        value = value.get_object()
    raise PdfValidationError("unsafe", "PDF contains an unsafe action chain.")


def _pdf_action_is_unsafe(value, *, automatic=False, depth=0):
    from pypdf.generic import ArrayObject, DictionaryObject

    if depth >= MAX_PDF_ACTION_DEPTH:
        return True

    value = _resolve_pdf_object(value)
    if isinstance(value, ArrayObject):
        return any(
            _pdf_action_is_unsafe(item, automatic=automatic, depth=depth + 1)
            for item in value
        )
    if not isinstance(value, DictionaryObject):
        return False

    action_type = str(value.get("/S") or "")
    if "/JS" in value or action_type in UNSAFE_PDF_ACTION_TYPES:
        return True
    if automatic and action_type and action_type not in SAFE_AUTOMATIC_PDF_ACTION_TYPES:
        return True

    next_action = value.get("/Next")
    return bool(
        next_action is not None
        and _pdf_action_is_unsafe(next_action, automatic=automatic, depth=depth + 1)
    )


def _pdf_additional_actions_are_unsafe(value):
    from pypdf.generic import DictionaryObject

    value = _resolve_pdf_object(value)
    if not isinstance(value, DictionaryObject):
        return True
    return any(_pdf_action_is_unsafe(action, automatic=True) for action in value.values())


def _pdf_form_fields_are_unsafe(value, seen=None, remaining=None):
    from pypdf.generic import ArrayObject, DictionaryObject

    seen = seen or set()
    remaining = remaining or [MAX_PDF_FORM_FIELDS]
    value = _resolve_pdf_object(value)
    if not isinstance(value, ArrayObject):
        return True

    for field_reference in value:
        field = _resolve_pdf_object(field_reference)
        if not isinstance(field, DictionaryObject):
            continue
        object_id = id(field)
        if object_id in seen:
            continue
        if remaining[0] <= 0:
            return True
        seen.add(object_id)
        remaining[0] -= 1

        if field.get("/A") is not None and _pdf_action_is_unsafe(field.get("/A")):
            return True
        if field.get("/AA") is not None and _pdf_additional_actions_are_unsafe(field.get("/AA")):
            return True
        if field.get("/Kids") is not None and _pdf_form_fields_are_unsafe(field.get("/Kids"), seen, remaining):
            return True
    return False


def _pdf_contains_unsafe_active_content(reader):
    from pypdf.generic import ArrayObject, DictionaryObject

    root = _resolve_pdf_object(reader.trailer.get("/Root"))
    if not isinstance(root, DictionaryObject):
        raise PdfValidationError("corrupt", "PDF catalog is missing or corrupt.")
    if any(key in root for key in ("/AF", "/Collection", "/JavaScript", "/JS")):
        return True

    names = _resolve_pdf_object(root.get("/Names")) if root.get("/Names") is not None else None
    if isinstance(names, DictionaryObject) and ("/JavaScript" in names or "/EmbeddedFiles" in names):
        return True

    acro_form = _resolve_pdf_object(root.get("/AcroForm")) if root.get("/AcroForm") is not None else None
    if isinstance(acro_form, DictionaryObject):
        if "/XFA" in acro_form:
            return True
        if acro_form.get("/Fields") is not None and _pdf_form_fields_are_unsafe(acro_form.get("/Fields")):
            return True

    open_action = root.get("/OpenAction")
    if open_action is not None and _pdf_action_is_unsafe(open_action, automatic=True):
        return True

    additional_actions = root.get("/AA")
    if additional_actions is not None and _pdf_additional_actions_are_unsafe(additional_actions):
        return True

    for page in reader.pages:
        if "/AF" in page:
            return True
        page_additional_actions = page.get("/AA")
        if page_additional_actions is not None and _pdf_additional_actions_are_unsafe(page_additional_actions):
            return True

        annotations = _resolve_pdf_object(page.get("/Annots")) if page.get("/Annots") is not None else None
        if not isinstance(annotations, ArrayObject):
            continue
        for annotation_reference in annotations:
            annotation = _resolve_pdf_object(annotation_reference)
            if not isinstance(annotation, DictionaryObject):
                continue
            if str(annotation.get("/Subtype") or "") in UNSAFE_PDF_ANNOTATION_TYPES:
                return True
            if annotation.get("/A") is not None and _pdf_action_is_unsafe(annotation.get("/A")):
                return True
            if annotation.get("/AA") is not None and _pdf_additional_actions_are_unsafe(annotation.get("/AA")):
                return True

    return False


def validate_pdf_document(data, settings=None):
    """Apply the shared PDF policy used by ingestion and authenticated preview."""
    if not data:
        raise PdfValidationError("empty", "PDF file is empty.")

    max_bytes = int(getattr(settings, "max_upload_bytes", len(data)) or len(data))
    if len(data) > max_bytes:
        raise PdfValidationError("too_large", "PDF exceeds the configured file-size limit.", status_code=413)
    if detect_file_type(data, "pdf", settings) != "pdf":
        raise PdfValidationError("invalid_signature", "File content does not have a valid PDF signature.")

    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise PdfValidationError("support_missing", "PDF support is not installed.", status_code=500) from error

    try:
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise PdfValidationError("encrypted", "Encrypted PDF documents cannot be previewed or ingested.")

        page_count = len(reader.pages)
        if page_count <= 0:
            raise PdfValidationError("no_pages", "PDF does not contain any pages.")
        if page_count > _rag_limit(settings, "rag_max_document_pages", 500):
            raise PdfValidationError("page_limit", "PDF has too many pages.", status_code=413)
        if _pdf_contains_unsafe_active_content(reader):
            raise PdfValidationError(
                "unsafe",
                "PDF contains active or embedded content that is not allowed for inline preview.",
            )
        return reader
    except PdfValidationError:
        raise
    except Exception as error:
        raise PdfValidationError("corrupt", "PDF is corrupt or uses an unsupported structure.") from error


def validate_pdf_for_inline_preview(data, settings=None):
    """Validate stored bytes and expose reason-specific preview error codes."""
    preview_codes = {
        "empty": "preview_pdf_empty",
        "too_large": "preview_pdf_too_large",
        "invalid_signature": "preview_invalid_pdf",
        "support_missing": "preview_pdf_support_missing",
        "corrupt": "preview_corrupt_pdf",
        "encrypted": "preview_encrypted_pdf",
        "no_pages": "preview_pdf_has_no_pages",
        "page_limit": "preview_pdf_page_limit_exceeded",
        "unsafe": "preview_unsafe_pdf",
    }
    try:
        return validate_pdf_document(data, settings)
    except PdfValidationError as error:
        raise UploadError(
            str(error),
            status_code=error.status_code,
            code=preview_codes[error.reason],
        ) from error


def read_uploaded_file(file_storage, settings):
    filename = sanitize_filename(file_storage.filename)
    extension = extension_for(filename)
    raw = file_storage.read()
    size = len(raw)

    if extension not in {item for spec in FILE_TYPE_ALLOWLIST.values() for item in spec["extensions"]}:
        raise UploadError("Unsupported file type.")
    if size <= 0:
        raise UploadError(f"{filename} is empty.", code="empty_file")
    if size > settings.max_upload_bytes:
        raise UploadError(
            f"{filename} exceeds the {settings.max_upload_mb} MB upload limit.",
            status_code=413,
            code="file_too_large",
        )

    detected = detect_file_type(raw, extension, settings)
    if detected == "invalid_docx":
        raise UploadError("DOCX content is corrupt or is not a valid OpenXML document.", code="corrupt_document")
    spec = FILE_TYPE_ALLOWLIST.get(detected)
    if not spec:
        raise UploadError("File content does not match a supported upload format.", code="invalid_file_content")
    if extension not in spec["extensions"]:
        raise UploadError("File extension does not match its detected content type.", code="invalid_file_content")
    if spec["kind"] == "image" and size > settings.max_image_bytes:
        raise UploadError("Image is larger than the configured image limit.", status_code=413, code="image_too_large")

    return {
        "filename": filename,
        "raw": raw,
        "size": size,
        "mime_type": spec["mime_type"],
        "kind": spec["kind"],
        "detected_type": detected,
    }


def extract_text(filename, mime_type, data, settings=None):
    pages = extract_text_pages(filename, mime_type, data, settings)
    return "\n\n".join(page["content"] for page in pages).strip()


def extract_text_pages(filename, mime_type, data, settings=None):
    started_at = time.monotonic()
    extension = extension_for(filename)
    if extension in TEXT_EXTENSIONS:
        return _validate_page_and_text_limits(
            [{"content": _validate_utf8_text(data), "page_number": None}], settings, started_at
        )
    if extension == "pdf":
        try:
            reader = validate_pdf_document(data, settings)
            pages = []
            for index, page in enumerate(reader.pages, start=1):
                _check_ingestion_deadline(started_at, settings)
                content = (page.extract_text() or "").strip()
                if content:
                    pages.append({"content": content, "page_number": index})
            return _validate_page_and_text_limits(pages, settings, started_at)
        except UploadError:
            raise
        except PdfValidationError as error:
            ingestion_codes = {
                "support_missing": "pdf_support_missing",
                "too_large": "file_too_large",
                "page_limit": "document_page_limit_exceeded",
                "encrypted": "encrypted_document",
                "unsafe": "unsafe_document",
            }
            raise UploadError(
                str(error),
                status_code=error.status_code,
                code=ingestion_codes.get(error.reason, "corrupt_document"),
            ) from error
        except Exception as error:
            raise UploadError("Could not extract text from this PDF.", code="corrupt_document") from error
    if extension == "docx":
        try:
            from docx import Document
            document = Document(BytesIO(data))
            _check_ingestion_deadline(started_at, settings)
            return _validate_page_and_text_limits(
                [{"content": "\n".join(p.text for p in document.paragraphs if p.text).strip(), "page_number": None}],
                settings,
                started_at,
            )
        except ImportError as error:
            raise UploadError("DOCX upload support is not installed.", status_code=500, code="docx_support_missing") from error
        except Exception as error:
            raise UploadError("Could not extract text from this DOCX file.", code="corrupt_document") from error
    raise UploadError("Unsupported file type.")


def file_to_data_url(mime_type, data):
    return f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"


def process_uploaded_payload(uploaded, settings):
    if uploaded["kind"] == "image":
        return {"id": "", "kind": "image", "name": uploaded["filename"], "mimeType": uploaded["mime_type"], "mime_type": uploaded["mime_type"], "size": uploaded["size"], "dataUrl": file_to_data_url(uploaded["mime_type"], uploaded["raw"])}
    pages = extract_text_pages(uploaded["filename"], uploaded["mime_type"], uploaded["raw"], settings)
    content = "\n\n".join(page["content"] for page in pages).strip()
    if not content:
        raise UploadError(f"No readable text was found in {uploaded['filename']}.", code="empty_extracted_text")
    return {"id": "", "kind": "text", "name": uploaded["filename"], "mimeType": uploaded["mime_type"], "mime_type": uploaded["mime_type"], "size": uploaded["size"], "content": content[:settings.max_attachment_chars], "_source_bytes": uploaded["raw"], "_pages": pages}


def process_uploaded_file(file_storage, settings):
    return process_uploaded_payload(read_uploaded_file(file_storage, settings), settings)


def process_uploaded_document_payload(uploaded, settings):
    if uploaded["kind"] == "image":
        raise UploadError("Images are not supported for document RAG search.", code="unsupported_document")
    pages = extract_text_pages(uploaded["filename"], uploaded["mime_type"], uploaded["raw"], settings)
    if not pages:
        raise UploadError(f"No readable text was found in {uploaded['filename']}.", code="empty_extracted_text")
    return {"filename": uploaded["filename"], "mime_type": uploaded["mime_type"], "size": uploaded["size"], "raw": uploaded["raw"], "pages": pages, "content": "\n\n".join(page["content"] for page in pages).strip()}


def process_uploaded_document(file_storage, settings):
    return process_uploaded_document_payload(read_uploaded_file(file_storage, settings), settings)
