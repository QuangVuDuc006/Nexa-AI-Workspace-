from types import SimpleNamespace
from io import BytesIO
from pathlib import Path
import zipfile

import pytest

from conftest import login
from services.database import Document, db_session
from services.uploads import read_uploaded_file


def test_upload_accepts_text_and_rejects_unknown(client):
    token = login(client)
    response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(b"hello from a text file"), "notes.txt")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": token},
    )

    assert response.status_code == 200
    assert response.get_json()["attachment"]["content"] == "hello from a text file"

    bad_response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(b"binary"), "archive.zip")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": token},
    )

    assert bad_response.status_code == 422
    assert bad_response.get_json()["code"] == "unsupported_file"


def test_upload_uses_server_verified_content_not_client_mime(client):
    token = login(client)
    accepted = client.post(
        "/api/uploads",
        data={"file": (BytesIO(b"server verified text"), "notes.txt", "application/pdf")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": token},
    )
    disguised_pdf = client.post(
        "/api/uploads",
        data={"file": (BytesIO(b"<script>alert('xss')</script>"), "report.pdf", "application/pdf")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": token},
    )

    assert accepted.status_code == 200
    assert accepted.get_json()["attachment"]["mimeType"] == "text/plain"
    assert disguised_pdf.status_code == 422
    assert disguised_pdf.get_json()["code"] == "invalid_file_content"


def test_upload_rejects_path_traversal_binary_and_invalid_docx(app_module):
    app = app_module.create_app()
    settings = app.config["APP_SETTINGS"]

    traversal = read_uploaded_file(SimpleNamespace(filename="../../private.txt", read=lambda: b"safe text"), settings)
    assert traversal["filename"] == "private.txt"

    with pytest.raises(Exception) as binary_error:
        read_uploaded_file(SimpleNamespace(filename="notes.txt", read=lambda: b"text\x00binary"), settings)
    assert getattr(binary_error.value, "code", "") == "invalid_file_content"

    fake_docx = BytesIO()
    with zipfile.ZipFile(fake_docx, "w") as archive:
        archive.writestr("not-a-docx.txt", "no OpenXML document")
    with pytest.raises(Exception) as docx_error:
        read_uploaded_file(SimpleNamespace(filename="fake.docx", read=fake_docx.getvalue), settings)
    assert getattr(docx_error.value, "code", "") == "corrupt_document"


def test_server_accepts_pdf_signature_from_valid_pdf_bytes(app_module):
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    payload = BytesIO()
    writer.write(payload)
    uploaded = read_uploaded_file(SimpleNamespace(filename="valid.pdf", read=payload.getvalue), app_module.create_app().config["APP_SETTINGS"])

    assert uploaded["mime_type"] == "application/pdf"
    assert uploaded["kind"] == "text"


def test_valid_docx_and_hostile_filenames_stay_in_server_storage(app_module):
    from docx import Document as DocxDocument

    app = app_module.create_app()
    app.config.update(TESTING=True)
    docx_bytes = BytesIO()
    docx = DocxDocument()
    docx.add_paragraph("Valid DOCX content.")
    docx.save(docx_bytes)

    with app.test_client() as client:
        token = login(client, uid="upload-filename-security")
        valid_docx = client.post(
            "/api/documents/upload",
            data={"file": (BytesIO(docx_bytes.getvalue()), "valid.docx")},
            content_type="multipart/form-data",
            headers={"X-CSRF-Token": token},
        )
        assert valid_docx.status_code == 200

        for filename in (
            "/tmp/absolute.txt",
            r"C:\temp\absolute.txt",
            r"..\..\traversal.txt",
            r"..\mixed/escape.txt",
            "đề cương.txt",
            ("a" * 300) + ".txt",
        ):
            response = client.post(
                "/api/documents/upload",
                data={"file": (BytesIO(b"safe text"), filename)},
                content_type="multipart/form-data",
                headers={"X-CSRF-Token": token},
            )
            assert response.status_code == 200, response.get_json()

        for filename in ("....", "***"):
            response = client.post(
                "/api/documents/upload",
                data={"file": (BytesIO(b"safe text"), filename)},
                content_type="multipart/form-data",
                headers={"X-CSRF-Token": token},
            )
            assert response.status_code == 422

    settings = app.config["APP_SETTINGS"]
    storage_root = Path(settings.upload_storage_dir).resolve()
    db = db_session()
    documents = db.query(Document).filter(Document.user_id == "upload-filename-security").all()
    assert len(documents) == 7
    for document in documents:
        stored = Path(document.storage_path).resolve()
        assert storage_root in stored.parents
        assert stored.name == f"{document.id}.{document.filename.rsplit('.', 1)[-1]}"


def test_streaming_chat_persists_messages(app_module, monkeypatch):
    routed_requests = []

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_requests.append((provider_id, model))
            return SimpleNamespace(
                provider="fake",
                model="fake-model",
                chunks=iter(["hello", " stream"]),
            )

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client)
        response = client.post(
            "/api/chat/stream",
            json={
                "conversationId": "conv-stream-test",
                "conversationTitle": "Stream test",
                "userMessageId": "msg-user-stream",
                "assistantMessageId": "msg-ai-stream",
                "message": "Say hello",
                "provider": "attacker-controlled-provider",
                "model": "attacker-controlled-model",
                "attachments": [],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200
        assert b'"type": "token"' in response.data
        assert b"hello" in response.data
        assert b"stream" in response.data
        assert routed_requests == [(None, None)]

        conversation = client.get("/api/conversations/conv-stream-test")

        assert conversation.status_code == 200
        messages = conversation.get_json()["conversation"]["messages"]
        assert [message["role"] for message in messages] == ["user", "ai"]
        assert messages[1]["text"] == "hello stream"
        assert messages[1]["provider"] == "fake"
        assert messages[1]["model"] == "fake-model"


def test_deleting_conversation_removes_linked_document_file(app_module, monkeypatch):
    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            return SimpleNamespace(
                provider="fake",
                model="fake-model",
                chunks=iter(["stored"]),
            )

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="conversation-document-cleanup")
        upload = client.post(
            "/api/uploads",
            data={"file": (BytesIO(b"conversation linked source"), "source-notes.txt")},
            content_type="multipart/form-data",
            headers={"X-CSRF-Token": token},
        )
        assert upload.status_code == 200
        attachment = upload.get_json()["attachment"]
        document_id = attachment["documentId"]

        db = db_session()
        document = db.get(Document, document_id)
        storage_path = Path(document.storage_path)
        assert storage_path.exists()

        chat = client.post(
            "/api/chat",
            json={
                "conversationId": "conv-linked-document-cleanup",
                "conversationTitle": "Cleanup",
                "userMessageId": "msg-linked-document-cleanup",
                "assistantMessageId": "msg-linked-document-cleanup-ai",
                "message": "Use this document.",
                "attachments": [attachment],
            },
            headers={"X-CSRF-Token": token},
        )
        assert chat.status_code == 200

        deleted = client.delete(
            "/api/conversations/conv-linked-document-cleanup",
            headers={"X-CSRF-Token": token},
        )

        assert deleted.status_code == 200
        assert not storage_path.exists()
        assert db.get(Document, document_id) is None


def test_clear_history_removes_unreferenced_uploaded_documents(client):
    token = login(client, uid="clear-history-orphan-doc")
    upload = client.post(
        "/api/uploads",
        data={"file": (BytesIO(b"uploaded but never sent"), "orphan-notes.txt")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": token},
    )
    assert upload.status_code == 200
    document_id = upload.get_json()["attachment"]["documentId"]

    db = db_session()
    document = db.get(Document, document_id)
    storage_path = Path(document.storage_path)
    assert storage_path.exists()

    cleared = client.delete("/api/conversations", headers={"X-CSRF-Token": token})

    assert cleared.status_code == 200
    assert not storage_path.exists()
    assert db.get(Document, document_id) is None
