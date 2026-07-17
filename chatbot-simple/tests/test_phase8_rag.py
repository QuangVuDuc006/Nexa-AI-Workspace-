import json
import logging
import re
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import func, select

from conftest import login
from services.app_config import load_settings
from services.database import Attachment, Conversation, Document, DocumentChunk, Message, User, db_session, utc_now
from services.rag.chunking import DEFAULT_CHUNK_OVERLAP_CHARS, DEFAULT_CHUNK_SIZE_CHARS, chunk_text
from services.rag.embedding_service import EmbeddingError
from services.rag.rag_context_builder import format_context_result
from services.uploads import extract_text_pages


def provider_text(messages):
    return "\n".join(f"{message['role']}: {message['content']}" for message in messages)


def citation_ids_by_filename(messages):
    matches = re.findall(
        r'"filename": "([^"]+)".*?"citation_id": "([1-9]\d*)"',
        provider_text(messages),
    )
    return {filename: marker_id for filename, marker_id in matches}


def test_chunk_metadata_includes_start_and_end_chars():
    chunks = chunk_text("Intro text.\n\nBody text for retrieval.", chunk_size_chars=500, overlap_chars=0)

    assert chunks[0]["start_char"] == 0
    assert chunks[0]["end_char"] == len("Intro text.\n\nBody text for retrieval.")
    assert chunks[0]["source_excerpt"] == "Intro text. Body text for retrieval."


def test_chunk_metadata_captures_markdown_heading_section_title():
    chunks = chunk_text("## Installation\nRun the setup command.\n\nUsage\nAsk a question.", chunk_size_chars=500, overlap_chars=0)

    assert chunks[0]["section_title"] == "Installation"


def test_rag_config_defaults_are_tuned_for_moderate_context(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("SECRET_KEY", "test-secret")

    for name in (
        "RAG_TOP_K", "RAG_CHUNK_SIZE_CHARS", "RAG_CHUNK_OVERLAP_CHARS",
        "RAG_RETRIEVAL_MODE", "RAG_CANDIDATE_K", "RAG_HYBRID_SEMANTIC_WEIGHT", "RAG_MIN_RELEVANCE_SCORE",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = load_settings(tmp_path)

    assert settings.rag_top_k == 5
    assert settings.rag_chunk_size_chars == 1500
    assert settings.rag_chunk_overlap_chars == 250
    assert settings.rag_retrieval_mode == "hybrid"
    assert settings.rag_candidate_k == 20
    assert settings.rag_hybrid_semantic_weight == 0.65
    assert settings.rag_min_relevance_score == 0.08
    assert DEFAULT_CHUNK_SIZE_CHARS == 1500
    assert DEFAULT_CHUNK_OVERLAP_CHARS == 250


def upload_document(client, token, content, filename="notes.txt"):
    return client.post(
        "/api/documents/upload",
        data={"file": (BytesIO(content.encode("utf-8")), filename)},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": token},
    )


def upload_document_bytes(client, token, content, filename):
    return client.post(
        "/api/documents/upload",
        data={"file": (BytesIO(content), filename)},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": token},
    )


def valid_pdf_bytes():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    payload = BytesIO()
    writer.write(payload)
    return payload.getvalue()


def searchable_pdf_bytes(harmless_destination_count=0):
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, TextStringObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
    })
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 720 Td (Preview validation test) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    if harmless_destination_count:
        destinations = ArrayObject()
        for index in range(harmless_destination_count):
            destinations.extend([
                TextStringObject(f"destination-{index}"),
                ArrayObject([page.indirect_reference, NameObject("/Fit")]),
            ])
        writer._root_object[NameObject("/Names")] = DictionaryObject({
            NameObject("/Dests"): DictionaryObject({NameObject("/Names"): destinations}),
        })
        writer._root_object[NameObject("/OpenAction")] = DictionaryObject({
            NameObject("/S"): NameObject("/GoTo"),
            NameObject("/D"): ArrayObject([page.indirect_reference, NameObject("/Fit")]),
        })

    payload = BytesIO()
    writer.write(payload)
    return payload.getvalue()


def searchable_pdf_with_pages(page_texts):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    font_reference = writer._add_object(font)

    for page_text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_reference}),
        })
        content = DecodedStreamObject()
        content.set_data(f"BT /F1 12 Tf 72 720 Td ({page_text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(content)

    payload = BytesIO()
    writer.write(payload)
    return payload.getvalue()


def replace_document_source_with_pdf(document_id, source_bytes=None):
    source_bytes = source_bytes or valid_pdf_bytes()
    db = db_session()
    saved = db.get(Document, document_id)
    Path(saved.storage_path).write_bytes(source_bytes)
    saved.filename = "source.pdf"
    saved.mime_type = "application/pdf"
    saved.size = len(source_bytes)
    db.commit()
    return source_bytes


def test_upload_document_creates_document(client):
    token = login(client, uid="rag-upload-doc")
    response = upload_document(client, token, "Alpha roadmap content about retrieval.")

    assert response.status_code == 200
    document = response.get_json()["document"]
    assert document["filename"] == "notes.txt"

    db = db_session()
    saved = db.get(Document, document["id"])
    assert saved is not None
    assert saved.user_id == "rag-upload-doc"


def test_upload_document_creates_chunks(client):
    token = login(client, uid="rag-upload-chunks")
    response = upload_document(
        client,
        token,
        "Alpha section.\n\n" + ("Beta retrieval content. " * 250),
    )

    assert response.status_code == 200
    document_id = response.get_json()["document"]["id"]

    db = db_session()
    chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id)).all())
    count = len(chunks)
    assert count >= 1
    assert chunks[0].start_char is not None
    assert chunks[0].end_char is not None
    assert chunks[0].source_excerpt


def test_document_search_returns_relevant_chunks(client):
    token = login(client, uid="rag-search-user")
    upload_document(client, token, "## Retrieval Policy\nAlpha retrieval policy lives here. Budget notes are separate.")

    response = client.post(
        "/api/documents/search",
        json={"query": "Alpha retrieval policy", "top_k": 3},
        headers={"X-CSRF-Token": token},
    )

    assert response.status_code == 200
    chunks = response.get_json()["chunks"]
    assert chunks
    assert chunks[0]["filename"] == "notes.txt"
    assert "Alpha retrieval policy" in chunks[0]["preview"]
    assert chunks[0]["sectionTitle"] == "Retrieval Policy"
    assert chunks[0]["startChar"] == 0
    assert chunks[0]["endChar"] is not None
    assert chunks[0]["sourceExcerpt"]
    assert "embedding" not in chunks[0]
    assert "documentId" in chunks[0]


def test_document_search_is_user_isolated(client):
    token_a = login(client, uid="rag-user-a", email="a@example.com")
    upload_document(client, token_a, "Only user A has the private Alpha launch plan.")

    token_b = login(client, uid="rag-user-b", email="b@example.com")
    response = client.post(
        "/api/documents/search",
        json={"query": "private Alpha launch plan", "top_k": 5},
        headers={"X-CSRF-Token": token_b},
    )

    assert response.status_code == 200
    assert response.get_json()["chunks"] == []


def test_chat_route_includes_retrieved_rag_context(app_module, monkeypatch):
    routed_messages = []

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter(["Use source [[cite:1]]."]))

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="rag-chat-user")
        upload = upload_document(client, token, "Nexa RAG uses chunk retrieval and source citations.")
        assert upload.status_code == 200

        response = client.post(
            "/api/chat",
            json={
                "conversationId": "conv-rag-chat",
                "conversationTitle": "RAG chat",
                "userMessageId": "msg-rag-user",
                "assistantMessageId": "msg-rag-ai",
                "message": "How does Nexa RAG use retrieval citations?",
                "attachments": [],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200, response.get_json()
        assert routed_messages
        provider_input = provider_text(routed_messages[0])
        assert "Retrieved document context:" in provider_input
        assert "Retrieved-document answer rules:" in provider_input
        assert "Use retrieved chunks as evidence" in provider_input
        assert "Group related chunks into coherent sections" in provider_input
        assert "Do not only list file snippets" in provider_input
        assert "each major point should have at least 2-4 sentences" in provider_input
        assert "Use only the provided source labels" in provider_input
        assert "Prefer one strongest, directly supporting citation" in provider_input
        assert "Do not cite general knowledge, transitions, opinions, or repeated nearby claims" in provider_input
        assert "Retrieved sources are candidates, not automatic citations" in provider_input
        assert "Do not create a final Sources section" in provider_input
        assert "[[source:1]] notes.txt - chunk 1 - chars 0-" in provider_input
        assert "Nexa RAG uses chunk retrieval and source citations." in provider_input
        data = response.get_json()
        assert data["citations"][0]["filename"] == "notes.txt"
        assert data["citations"][0]["label"] in provider_input
        assert data["citations"][0]["id"] == "1"
        assert data["citations"][0]["citation_id"] == "1"
        assert data["citations"][0]["document_id"]
        assert data["citations"][0]["chunk_id"]
        assert data["citations"][0]["chunkId"] == data["citations"][0]["chunk_id"]
        assert data["citations"][0]["url"].startswith("/api/documents/")
        assert data["citations"][0]["previewUrl"] == ""
        assert data["assistant_message"]["citations"][0]["filename"] == "notes.txt"
        assert data["citations"][0]["source"] == "notes.txt - chunk 1"
        assert data["reply"] == "Use source [[cite:1]]."
        assert "Sources:" not in data["reply"]
        assert "documentId" in data["citations"][0]
        assert "embedding" not in data["citations"][0]

        reloaded = client.get("/api/conversations/conv-rag-chat")
        assert reloaded.status_code == 200
        persisted_messages = reloaded.get_json()["conversation"]["messages"]
        persisted_assistant = next(message for message in persisted_messages if message["id"] == "msg-rag-ai")
        assert persisted_assistant["citations"] == data["citations"]


def test_streaming_chat_persists_only_valid_model_citations(app_module, monkeypatch):
    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            return SimpleNamespace(
                provider="fake",
                model="fake-model",
                chunks=iter(["Grounded fact. [[cite:1]] Invalid marker [[cite:999]]."]),
            )

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="rag-stream-citation-user")
        upload = upload_document(client, token, "Grounded fact from the uploaded document.")
        attachment = upload.get_json()["document"]
        response = client.post(
            "/api/chat/stream",
            json={
                "conversationId": "conv-rag-stream-citations",
                "conversationTitle": "Stream citations",
                "userMessageId": "msg-rag-stream-user",
                "assistantMessageId": "msg-rag-stream-ai",
                "message": "What fact is grounded?",
                "attachments": [{
                    "kind": "text",
                    "name": attachment["filename"],
                    "mimeType": attachment["mimeType"],
                    "documentId": attachment["id"],
                }],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200
        events = [json.loads(line) for line in response.data.decode("utf-8").splitlines()]
        meta = next(event for event in events if event["type"] == "meta")
        done = next(event for event in events if event["type"] == "done")
        assert meta["citations"] == []
        assert done["reply"] == "Grounded fact. [[cite:1]] Invalid marker."
        assert [citation["id"] for citation in done["citations"]] == ["1"]

        reloaded = client.get("/api/conversations/conv-rag-stream-citations")
        persisted = next(
            message
            for message in reloaded.get_json()["conversation"]["messages"]
            if message["id"] == "msg-rag-stream-ai"
        )
        assert persisted["text"] == done["reply"]
        assert persisted["citations"] == done["citations"]


def test_chat_route_balances_rag_context_across_attached_documents(app_module, monkeypatch, caplog):
    routed_messages = []
    caplog.set_level(logging.INFO)
    caplog.set_level(logging.INFO, logger="services.rag.document_service")

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter(["Balanced context."]))

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="rag-attached-balance-user")
        attachments = []

        for index in range(1, 5):
            response = client.post(
                "/api/uploads",
                data={
                    "file": (
                        BytesIO(f"Attached file {index} has unique marker attached-balance-{index}.".encode("utf-8")),
                        f"attached-{index}.txt",
                    )
                },
                content_type="multipart/form-data",
                headers={"X-CSRF-Token": token},
            )
            assert response.status_code == 200
            attachments.append(response.get_json()["attachment"])

        response = client.post(
            "/api/chat",
            json={
                "conversationId": "conv-attached-balance",
                "conversationTitle": "Attached balance",
                "userMessageId": "msg-attached-balance-user",
                "assistantMessageId": "msg-attached-balance-ai",
                "message": "Summarize all attached files.",
                "attachments": attachments,
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200, response.get_json()
        reloaded = client.get("/api/conversations/conv-attached-balance")
        persisted = next(
            message
            for message in reloaded.get_json()["conversation"]["messages"]
            if message["id"] == "msg-attached-balance-ai"
        )

    assert routed_messages
    logged = "\n".join(record.getMessage() for record in caplog.records)

    for index in range(1, 5):
        assert f"attached-{index}.txt" in provider_text(routed_messages[0])
        assert f"attached-balance-{index}" in provider_text(routed_messages[0])
        assert f"RAG ingestion complete" in logged
        assert "RAG retrieval completed" in logged

    assert "mode=document_sweep" in logged
    assert '"filename": "attached-1.txt"' in provider_text(routed_messages[0])
    assert "separate clearly named section for each file" in provider_text(routed_messages[0])

    data = response.get_json()
    assert data["citations"] == []
    assert persisted["citations"] == []


def test_legacy_upload_indexes_full_text_not_attachment_preview(app_module, monkeypatch):
    routed_messages = []

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter(["Full text indexed."]))

    monkeypatch.setenv("MAX_ATTACHMENT_CHARS", "24")
    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="rag-full-upload-user")
        hidden_marker = "full-index-marker-after-preview"
        upload = client.post(
            "/api/uploads",
            data={
                "file": (
                    BytesIO((("Preview only. " * 20) + hidden_marker).encode("utf-8")),
                    "long-upload.txt",
                )
            },
            content_type="multipart/form-data",
            headers={"X-CSRF-Token": token},
        )
        assert upload.status_code == 200
        attachment = upload.get_json()["attachment"]
        assert hidden_marker not in attachment["content"]

        response = client.post(
            "/api/chat",
            json={
                "conversationId": "conv-full-upload",
                "conversationTitle": "Full upload",
                "userMessageId": "msg-full-upload-user",
                "assistantMessageId": "msg-full-upload-ai",
                "message": "Summarize all uploaded files.",
                "attachments": [attachment],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200, response.get_json()

    assert routed_messages
    assert hidden_marker in provider_text(routed_messages[0])


def test_attached_document_with_no_chunks_adds_diagnostic(app_module, monkeypatch):
    routed_messages = []

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter(["Diagnostic noted."]))

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="rag-empty-doc-user")
        db = db_session()
        from services.rag.document_service import create_document

        document = create_document(db, "rag-empty-doc-user", "empty.pdf", "application/pdf")
        db.commit()

        response = client.post(
            "/api/chat",
            json={
                "conversationId": "conv-empty-doc",
                "conversationTitle": "Empty doc",
                "userMessageId": "msg-empty-doc-user",
                "assistantMessageId": "msg-empty-doc-ai",
                "message": "Summarize all uploaded files.",
                "attachments": [{
                    "kind": "text",
                    "name": "empty.pdf",
                    "mimeType": "application/pdf",
                    "documentId": document.id,
                }],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200, response.get_json()

    assert routed_messages
    assert '"type": "retrieval_diagnostics"' in provider_text(routed_messages[0])
    assert "No chunks were saved for this file after extraction/chunking." in provider_text(routed_messages[0])
    assert "explicitly name the affected file" in provider_text(routed_messages[0])


def test_multi_file_summary_sweeps_current_conversation_documents(app_module, monkeypatch, caplog):
    routed_messages = []
    caplog.set_level(logging.WARNING)

    filenames = [
        "4-PointProcessing.pdf",
        "5-SpatialFiltering1.pdf",
        "6-SpatialFiltering2.pdf",
        "7-FrequencyFiltering.pdf",
    ]

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            marker_ids = citation_ids_by_filename(message)
            reply = "\n".join(
                f"### {filename}\nCovered. [[cite:{marker_ids[filename]}]]"
                for filename in filenames
            )
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter([reply]))

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        user_id = "rag-conversation-sweep-user"
        token = login(client, uid=user_id)
        db = db_session()
        db.add(User(id=user_id, email="sweep@example.com", display_name="Sweep"))
        conversation = Conversation(id="conv-document-sweep", user_id=user_id, title="Document sweep")
        message = Message(id="msg-document-sweep-seed", conversation_id=conversation.id, role="user", text="Uploaded files.")
        db.add(conversation)
        db.add(message)

        from services.rag.document_service import create_document_with_chunks

        for index, filename in enumerate(filenames, start=1):
            marker = f"sweep-marker-{index}"
            document, _chunks = create_document_with_chunks(
                db,
                user_id,
                filename,
                "application/pdf",
                [
                    {"content": f"{filename} introduction {marker}. " * 90, "page_number": 1},
                    {"content": f"{filename} representative middle content {marker}. " * 90, "page_number": 2},
                    {"content": f"{filename} closing summary {marker}. " * 90, "page_number": 3},
                ],
                app.config["APP_SETTINGS"],
            )
            db.add(Attachment(
                id=f"att-document-sweep-{index}",
                message_id=message.id,
                kind="text",
                name=filename,
                mime_type="application/pdf",
                document_id=document.id,
                created_at=utc_now(),
            ))

        db.commit()

        response = client.post(
            "/api/chat",
            json={
                "conversationId": conversation.id,
                "conversationTitle": "Document sweep",
                "userMessageId": "msg-document-sweep-user",
                "assistantMessageId": "msg-document-sweep-ai",
                "message": "tóm tắt các nội dung cần biết trong tất cả file",
                "attachments": [],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200, response.get_json()

    assert routed_messages
    context = provider_text(routed_messages[0])
    logged = "\n".join(record.getMessage() for record in caplog.records)

    assert len(context) <= 40_000
    assert "mode=document_sweep" in logged
    assert "RAG document sweep documents" in logged

    for index, filename in enumerate(filenames, start=1):
        assert f'"filename": "{filename}"' in context
        assert f"sweep-marker-{index}" in context
        assert "document_id=" in logged
        assert "selected_chunk_count=" in logged
        assert "token_estimate=" in logged
        assert "selected_chars=" in logged

    data = response.get_json()
    assert all(f"### {filename}" in data["reply"] for filename in filenames)
    assert {citation["filename"] for citation in data["citations"]} == set(filenames)


def test_multi_file_summary_sweeps_user_documents_when_no_attachments(app_module, monkeypatch, caplog):
    routed_messages = []
    caplog.set_level(logging.WARNING)
    filenames = [
        "4-PointProcessing.pdf",
        "5-SpatialFiltering1.pdf",
        "6-SpatialFiltering2.pdf",
        "7-FrequencyFiltering.pdf",
    ]

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            marker_ids = citation_ids_by_filename(message)
            reply = " ".join(f"{filename} summarized. [[cite:{marker_ids[filename]}]]" for filename in filenames)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter([reply]))

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        user_id = "rag-user-document-fallback"
        token = login(client, uid=user_id)
        db = db_session()

        from services.rag.document_service import create_document_with_chunks

        for index, filename in enumerate(filenames, start=1):
            create_document_with_chunks(
                db,
                user_id,
                filename,
                "application/pdf",
                [{"content": f"{filename} standalone marker fallback-{index}. " * 120, "page_number": 1}],
                app.config["APP_SETTINGS"],
                source_bytes=f"{filename} source bytes".encode("utf-8"),
            )

        db.commit()

        response = client.post(
            "/api/chat",
            json={
                "conversationId": "conv-user-doc-fallback",
                "conversationTitle": "User docs fallback",
                "userMessageId": "msg-user-doc-fallback-user",
                "assistantMessageId": "msg-user-doc-fallback-ai",
                "message": "tóm tắt tất cả nội dung cần biết trong file",
                "attachments": [],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200, response.get_json()

    assert routed_messages
    context = provider_text(routed_messages[0])
    logged = "\n".join(record.getMessage() for record in caplog.records)

    assert "RAG all-user-document fallback" in logged
    assert "mode=document_sweep" in logged

    for index, filename in enumerate(filenames, start=1):
        assert f'"filename": "{filename}"' in context
        assert f"fallback-{index}" in context

    assert {citation["filename"] for citation in response.get_json()["citations"]} == set(filenames)


def test_multi_file_summary_context_budget_preserves_every_document_section(app_module, monkeypatch, caplog):
    routed_messages = []
    caplog.set_level(logging.WARNING)
    filenames = [
        "7-FrequencyFiltering.pdf",
        "6-SpatialFiltering2.pdf",
        "5-SpatialFiltering1.pdf",
        "4-PointProcessing.pdf",
    ]

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter(["Budgeted."]))

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        user_id = "rag-long-sweep-user"
        token = login(client, uid=user_id)
        db = db_session()
        db.add(User(id=user_id, email="long-sweep@example.com", display_name="Long Sweep"))
        conversation = Conversation(id="conv-long-sweep", user_id=user_id, title="Long sweep")
        message = Message(id="msg-long-sweep-seed", conversation_id=conversation.id, role="user", text="Uploaded long files.")
        db.add(conversation)
        db.add(message)

        from services.rag.document_service import create_document_with_chunks

        for index, filename in enumerate(filenames, start=1):
            marker = f"long-sweep-marker-{index}"
            pages = [
                {
                    "content": (
                        f"{filename} page {page} {marker}. "
                        + ("important lecture content for filtering and image processing. " * 120)
                    ),
                    "page_number": page,
                }
                for page in range(1, 9)
            ]
            document, _chunks = create_document_with_chunks(
                db,
                user_id,
                filename,
                "application/pdf",
                pages,
                app.config["APP_SETTINGS"],
            )
            db.add(Attachment(
                id=f"att-long-sweep-{index}",
                message_id=message.id,
                kind="text",
                name=filename,
                mime_type="application/pdf",
                document_id=document.id,
                created_at=utc_now(),
            ))

        db.commit()

        response = client.post(
            "/api/chat",
            json={
                "conversationId": conversation.id,
                "conversationTitle": "Long sweep",
                "userMessageId": "msg-long-sweep-user",
                "assistantMessageId": "msg-long-sweep-ai",
                "message": "tom tat cac noi dung can biet trong tat ca file",
                "attachments": [],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200, response.get_json()

    assert routed_messages
    context = provider_text(routed_messages[0])
    logged = "\n".join(record.getMessage() for record in caplog.records)

    assert len(context) <= 40_000
    assert context.count('"filename": ') >= 4
    assert "mode=document_sweep" in logged
    assert "char_budget=" in logged
    assert "selected_chars=" in logged

    for index, filename in enumerate(filenames, start=1):
        assert f'"filename": "{filename}"' in context
        assert f"long-sweep-marker-{index}" in context


def test_current_request_attachments_do_not_mix_old_conversation_documents(app_module, monkeypatch, caplog):
    routed_messages = []
    caplog.set_level(logging.WARNING)
    current_filenames = [
        "5-SpatialFiltering1.pdf",
        "6-SpatialFiltering2.pdf",
        "7-FrequencyFiltering.pdf",
    ]

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter(["Scoped answer."]))

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        user_id = "rag-request-scope-user"
        token = login(client, uid=user_id)
        db = db_session()
        db.add(User(id=user_id, email="scope@example.com", display_name="Scope"))
        conversation = Conversation(id="conv-request-scope", user_id=user_id, title="Request scope")
        old_message = Message(id="msg-request-scope-old", conversation_id=conversation.id, role="user", text="Old upload.")
        db.add(conversation)
        db.add(old_message)

        from services.rag.document_service import create_document_with_chunks

        old_document, _chunks = create_document_with_chunks(
            db,
            user_id,
            "Lec4_-_Design_Phase_Pt._1.pdf",
            "application/pdf",
            [{"content": "Old unrelated design lecture should not be retrieved.", "page_number": 1}],
            app.config["APP_SETTINGS"],
        )
        db.add(Attachment(
            id="att-request-scope-old",
            message_id=old_message.id,
            kind="text",
            name=old_document.filename,
            mime_type="application/pdf",
            document_id=old_document.id,
            created_at=utc_now(),
        ))

        db.commit()
        attachments = []

        for index, filename in enumerate(current_filenames, start=1):
            document, _chunks = create_document_with_chunks(
                db,
                user_id,
                filename,
                "application/pdf",
                [{"content": f"{filename} current request marker scope-current-{index}.", "page_number": 1}],
                app.config["APP_SETTINGS"],
            )
            attachments.append({
                "kind": "text",
                "name": filename,
                "mimeType": "application/pdf",
                "documentId": document.id,
            })

        db.commit()

        response = client.post(
            "/api/chat",
            json={
                "conversationId": conversation.id,
                "conversationTitle": "Request scope",
                "userMessageId": "msg-request-scope-user",
                "assistantMessageId": "msg-request-scope-ai",
                "message": "tổng hợp các kiến thức quan trọng trong file",
                "attachments": attachments,
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200, response.get_json()

    assert routed_messages
    context = provider_text(routed_messages[0])
    logged = "\n".join(record.getMessage() for record in caplog.records)

    assert "request_document_count=3 scoped_document_count=3" in logged
    assert "Lec4_-_Design_Phase_Pt._1.pdf" not in context
    assert "Lec4_-_Design_Phase_Pt._1.pdf" not in {citation["filename"] for citation in response.get_json()["citations"]}

    for index, filename in enumerate(current_filenames, start=1):
        assert f'"filename": "{filename}"' in context
        assert f"scope-current-{index}" in context


def test_chat_sources_include_page_section_and_chunk_without_internal_ids(app_module, monkeypatch):
    routed_messages = []

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter(["Installed with [[cite:1]]."]))

    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="rag-chat-source-user")
        db = db_session()
        from services.rag.document_service import create_document_with_chunks

        document, _chunks = create_document_with_chunks(
            db,
            "rag-chat-source-user",
            "guide.pdf",
            "application/pdf",
            [{"content": "Installation\nRun the installer for Nexa.", "page_number": 3}],
            app.config["APP_SETTINGS"],
        )
        db.commit()

        response = client.post(
            "/api/chat",
            json={
                "conversationId": "conv-rag-source",
                "conversationTitle": "RAG source",
                "userMessageId": "msg-rag-source-user",
                "assistantMessageId": "msg-rag-source-ai",
                "message": "How do I run the installer?",
                "attachments": [],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200
        data = response.get_json()
        assert document.id not in data["reply"]
        assert data["reply"] == "Installed with [[cite:1]]."
        assert "Sources:" not in data["reply"]
        assert data["citations"][0]["source"] == "guide.pdf - page 3 - section \"Installation\" - chunk 1"
        provider_input = provider_text(routed_messages[0])
        assert '"citation_id": "1"' in provider_input
        assert '"chunk_id":' in provider_input
        assert "guide.pdf" in provider_input


def test_chat_route_still_works_when_rag_is_disabled(app_module, monkeypatch):
    routed_messages = []

    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def prepare_stream(self, provider_id, message, model=None, attachments=None):
            routed_messages.append(message)
            return SimpleNamespace(provider="fake", model="fake-model", chunks=iter(["No RAG needed."]))

    monkeypatch.setenv("RAG_ENABLED", "false")
    monkeypatch.setattr(app_module, "ProviderRouter", FakeRouter)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="rag-disabled-user")
        response = client.post(
            "/api/chat",
            json={
                "conversationId": "conv-rag-disabled",
                "conversationTitle": "RAG disabled",
                "userMessageId": "msg-rag-disabled-user",
                "assistantMessageId": "msg-rag-disabled-ai",
                "message": "Hello without RAG.",
                "attachments": [],
            },
            headers={"X-CSRF-Token": token},
        )

        assert response.status_code == 200
        assert response.get_json()["reply"] == "No RAG needed."
        assert response.get_json()["citations"] == []
        assert "Retrieved document context:" not in provider_text(routed_messages[0])


def test_delete_document_removes_chunks(client):
    token = login(client, uid="rag-delete-user")
    upload = upload_document(client, token, "Delete me after chunking.")
    document_id = upload.get_json()["document"]["id"]

    deleted = client.delete(f"/api/documents/{document_id}", headers={"X-CSRF-Token": token})

    assert deleted.status_code == 200

    db = db_session()
    assert db.get(Document, document_id) is None
    assert db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document_id)) == 0


def test_document_content_endpoint_returns_uploaded_source_file(client):
    token = login(client, uid="rag-source-file-user")
    upload = upload_document(client, token, "Open this original source file.")
    document = upload.get_json()["document"]

    assert document["url"] == f"/api/documents/{document['id']}/content"

    response = client.get(document["url"])

    assert response.status_code == 200
    assert response.data == b"Open this original source file."
    assert response.headers["Content-Disposition"].startswith("attachment;")
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_document_preview_accepts_ingested_pdf_with_large_destination_catalog(client):
    token = login(client, uid="rag-pdf-preview-user")
    source_bytes = searchable_pdf_bytes(harmless_destination_count=5_100)
    upload = upload_document_bytes(client, token, source_bytes, "complex-valid.pdf")
    assert upload.status_code == 200, upload.get_json()
    document = upload.get_json()["document"]
    preview_url = f"/api/documents/{document['id']}/preview"

    head_response = client.head(preview_url)
    response = client.get(preview_url)

    assert head_response.status_code == 200
    assert head_response.headers["Content-Type"].startswith("application/pdf")
    assert response.status_code == 200
    assert response.data == source_bytes
    assert response.headers["Content-Type"].startswith("application/pdf")
    assert response.headers["Content-Disposition"].lower().startswith("inline;")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    assert response.headers["Content-Security-Policy"] == "frame-ancestors 'self'"
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert "sandbox" not in response.headers["Content-Security-Policy"]
    assert "private" in response.headers["Cache-Control"]


def test_document_pdf_download_remains_an_attachment(client):
    token = login(client, uid="rag-pdf-download-user")
    upload = upload_document(client, token, "Source content used to create the document record.")
    document = upload.get_json()["document"]
    source_bytes = replace_document_source_with_pdf(document["id"])

    response = client.get(f"/api/documents/{document['id']}/content")

    assert response.status_code == 200
    assert response.data == source_bytes
    assert response.headers["Content-Type"].startswith("application/pdf")
    assert response.headers["Content-Disposition"].lower().startswith("attachment;")
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_document_preview_hides_valid_pdf_from_non_owner(client):
    token = login(client, uid="rag-pdf-preview-owner")
    upload = upload_document_bytes(client, token, searchable_pdf_bytes(), "private.pdf")
    assert upload.status_code == 200
    document = upload.get_json()["document"]
    login(client, uid="rag-pdf-preview-other", email="other@example.com")

    response = client.get(f"/api/documents/{document['id']}/preview")

    assert response.status_code == 404
    assert response.get_json() == {
        "code": "document_not_found",
        "error": "Document was not found.",
    }


def test_document_preview_rejects_corrupt_file_claiming_to_be_pdf(client):
    token = login(client, uid="rag-corrupt-pdf-preview-user")
    upload = upload_document(client, token, "Not actually a PDF.")
    document = upload.get_json()["document"]

    db = db_session()
    saved = db.get(Document, document["id"])
    saved.filename = "fake.pdf"
    saved.mime_type = "application/pdf"
    db.commit()

    response = client.get(f"/api/documents/{document['id']}/preview")
    head_response = client.head(f"/api/documents/{document['id']}/preview")

    assert response.status_code == 422
    assert response.get_json() == {
        "code": "preview_invalid_pdf",
        "error": "File content does not have a valid PDF signature.",
    }
    assert head_response.headers["X-Document-Preview-Error-Code"] == "preview_invalid_pdf"
    assert head_response.headers["X-Document-Preview-Error-Message"] == response.get_json()["error"]
    assert not response.headers["Content-Type"].startswith("application/pdf")


def test_document_preview_rejects_missing_source_file(client):
    token = login(client, uid="rag-missing-pdf-preview-user")
    upload = upload_document(client, token, "Source file will be removed.")
    document = upload.get_json()["document"]

    db = db_session()
    saved = db.get(Document, document["id"])
    source_path = Path(saved.storage_path)
    saved.filename = "missing.pdf"
    saved.mime_type = "application/pdf"
    db.commit()
    source_path.unlink()

    response = client.get(f"/api/documents/{document['id']}/preview")

    assert response.status_code == 404
    assert response.get_json() == {
        "code": "preview_source_missing",
        "error": "Document source file is unavailable.",
    }


def test_document_preview_rejects_filename_and_storage_mismatches(client, tmp_path):
    token = login(client, uid="rag-invalid-pdf-storage-user")
    upload = upload_document(client, token, "Stored document metadata will be invalid.")
    document = upload.get_json()["document"]

    db = db_session()
    saved = db.get(Document, document["id"])
    saved.mime_type = "application/pdf"
    db.commit()

    filename_response = client.get(f"/api/documents/{document['id']}/preview")
    assert filename_response.status_code == 422
    assert filename_response.get_json()["code"] == "preview_filename_mismatch"

    saved = db.get(Document, document["id"])
    saved.filename = "invalid-storage.pdf"
    saved.storage_path = str(tmp_path.parent / "outside-upload-storage.pdf")
    db.commit()

    storage_response = client.get(f"/api/documents/{document['id']}/preview")
    assert storage_response.status_code == 422
    assert storage_response.get_json()["code"] == "preview_source_invalid"


def test_document_preview_rejects_pdf_with_active_javascript(client):
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_js("app.alert('active content')")
    payload = BytesIO()
    writer.write(payload)

    token = login(client, uid="rag-active-pdf-preview-user")
    rejected_upload = upload_document_bytes(client, token, payload.getvalue(), "active.pdf")
    assert rejected_upload.status_code == 422
    assert rejected_upload.get_json()["code"] == "unsafe_document"
    upload = upload_document(client, token, "Source content used to create the document record.")
    document = upload.get_json()["document"]
    replace_document_source_with_pdf(document["id"], payload.getvalue())

    response = client.get(f"/api/documents/{document['id']}/preview")

    assert response.status_code == 422
    assert response.get_json() == {
        "code": "preview_unsafe_pdf",
        "error": "PDF contains active or embedded content that is not allowed for inline preview.",
    }


def test_document_preview_rejects_encrypted_pdf(client):
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt("preview-password")
    payload = BytesIO()
    writer.write(payload)

    token = login(client, uid="rag-encrypted-pdf-preview-user")
    rejected_upload = upload_document_bytes(client, token, payload.getvalue(), "encrypted.pdf")
    assert rejected_upload.status_code == 422
    assert rejected_upload.get_json()["code"] == "encrypted_document"
    upload = upload_document(client, token, "Source content used to create the document record.")
    document = upload.get_json()["document"]
    replace_document_source_with_pdf(document["id"], payload.getvalue())

    response = client.get(f"/api/documents/{document['id']}/preview")

    assert response.status_code == 422
    assert response.get_json() == {
        "code": "preview_encrypted_pdf",
        "error": "Encrypted PDF documents cannot be previewed or ingested.",
    }


def test_document_preview_endpoint_rejects_non_pdf(client):
    token = login(client, uid="rag-non-pdf-preview-user")
    upload = upload_document(client, token, "Text documents are download-only.")
    document = upload.get_json()["document"]

    response = client.get(f"/api/documents/{document['id']}/preview")

    assert response.status_code == 422
    assert response.get_json() == {
        "code": "preview_not_pdf",
        "error": "Only PDF documents can be previewed inline.",
    }


def test_document_preview_validates_route_id_and_rejects_page_query(client):
    token = login(client, uid="rag-preview-parameter-user")
    upload = upload_document_bytes(client, token, searchable_pdf_bytes(), "parameters.pdf")
    document = upload.get_json()["document"]

    invalid_id = client.get("/api/documents/not-a-document-id/preview")
    query_page = client.get(f"/api/documents/{document['id']}/preview?page=1")

    assert invalid_id.status_code == 400
    assert invalid_id.get_json() == {
        "code": "invalid_document_id",
        "error": "Document ID is invalid.",
    }
    assert query_page.status_code == 400
    assert query_page.get_json() == {
        "code": "invalid_preview_query",
        "error": "PDF preview does not accept query parameters; use a #page=N browser fragment.",
    }


def test_pdf_rag_citation_includes_page_preview_url():
    document = SimpleNamespace(
        id="doc-preview-citation",
        filename="manual.pdf",
        mime_type="application/pdf",
        storage_path="/tmp/doc-preview-citation.pdf",
        last_used_at=None,
    )
    chunk = SimpleNamespace(
        id="chunk-preview-citation",
        page_number=7,
        chunk_index=0,
        section_title="Installation",
        start_char=0,
        end_char=28,
        source_excerpt="Install the application first.",
    )

    result = format_context_result([{
        "document": document,
        "chunk": chunk,
        "score": 0.93,
        "content": "Install the application first.",
    }])

    citation = result["citations"][0]
    assert citation["chunk_id"] == "chunk-preview-citation"
    assert citation["chunkId"] == citation["chunk_id"]
    assert citation["url"] == "/api/documents/doc-preview-citation/content#page=7"
    assert citation["previewUrl"] == "/api/documents/doc-preview-citation/preview#page=7"
    assert citation["preview_url"] == citation["previewUrl"]


def test_ingested_pdf_citation_points_to_physical_page_containing_its_evidence():
    evidence = "The deployment limit is exactly ten instances"
    source_bytes = searchable_pdf_with_pages([
        "Cover page without deployment details",
        evidence,
        "Appendix page without deployment details",
    ])

    pages = extract_text_pages("evidence.pdf", "application/pdf", source_bytes)
    chunks = chunk_text(pages)
    evidence_chunk = next(chunk for chunk in chunks if evidence in chunk["content"])
    document = SimpleNamespace(
        id="doc-physical-page",
        filename="evidence.pdf",
        mime_type="application/pdf",
        storage_path="/tmp/evidence.pdf",
        last_used_at=None,
    )
    chunk = SimpleNamespace(id="chunk-physical-page", **evidence_chunk)

    result = format_context_result([{
        "document": document,
        "chunk": chunk,
        "score": 0.99,
        "content": chunk.content,
    }])
    citation = result["citations"][0]

    assert [page["page_number"] for page in pages] == [1, 2, 3]
    assert evidence in pages[1]["content"]
    assert evidence not in pages[0]["content"]
    assert evidence not in pages[2]["content"]
    assert citation["chunk_id"] == "chunk-physical-page"
    assert citation["page_number"] == 2
    assert citation["source_excerpt"] and evidence in citation["source_excerpt"]
    assert citation["previewUrl"] == "/api/documents/doc-physical-page/preview#page=2"


def test_upload_size_limit_returns_json_error(app_module, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="upload-size-limit-user")
        response = client.post(
            "/api/documents/upload",
            data={"file": (BytesIO(b"x" * ((1024 * 1024) + 1)), "large.txt")},
            content_type="multipart/form-data",
            headers={"X-CSRF-Token": token},
        )

    assert response.status_code == 413
    assert response.is_json
    assert response.get_json()["code"] == "file_too_large"
    assert "1 MB upload limit" in response.get_json()["error"]


def test_embedding_failures_are_redacted_from_client_and_logs(app_module, monkeypatch, caplog):
    sensitive_error = "Embedding failed for key sk-secret-value at /internal/path/database.db"

    def fail_embedding(*_args, **_kwargs):
        raise EmbeddingError(sensitive_error)

    monkeypatch.setattr("routes.document_routes.create_document_with_chunks", fail_embedding)
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client, caplog.at_level(logging.WARNING):
        token = login(client, uid="embedding-redaction-user")
        response = client.post(
            "/api/documents/upload",
            data={"file": (BytesIO(b"safe document"), "notes.txt")},
            content_type="multipart/form-data",
            headers={"X-CSRF-Token": token},
        )

    assert response.status_code == 502
    assert response.get_json() == {
        "code": "embedding_failed",
        "error": "Document embedding is temporarily unavailable. Please try again later.",
    }
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "sk-secret-value" not in logged
    assert "/internal/path" not in logged


def test_document_count_quota_blocks_new_upload(app_module, monkeypatch):
    monkeypatch.setenv("MAX_DOCUMENTS_PER_USER", "1")
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="document-count-quota-user")
        first = upload_document(client, token, "First document content.")
        second = upload_document(client, token, "Second document content.", filename="second.txt")

    assert first.status_code == 200
    assert second.status_code == 403
    assert second.get_json()["error"] == "Storage limit reached. Delete old files or upgrade your plan before uploading more files."


def test_upload_storage_quota_blocks_new_document(app_module, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_STORAGE_MB_PER_USER", "1")
    monkeypatch.setenv("RAG_CHUNK_SIZE_CHARS", "2000000")
    monkeypatch.setenv("RAG_CHUNK_OVERLAP_CHARS", "0")
    app = app_module.create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        token = login(client, uid="storage-quota-user")
        first = upload_document(client, token, "a" * (850 * 1024))
        second = upload_document(client, token, "b" * (250 * 1024), filename="second.txt")

    assert first.status_code == 200
    assert second.status_code == 403
    assert second.get_json()["error"] == "Storage limit reached. Delete old files or upgrade your plan before uploading more files."


def test_delete_document_removes_physical_source_file(client):
    token = login(client, uid="document-file-delete-user")
    upload = upload_document(client, token, "Delete this source file.")
    document_id = upload.get_json()["document"]["id"]

    db = db_session()
    document = db.get(Document, document_id)
    storage_path = Path(document.storage_path)

    assert storage_path.exists()
    assert storage_path.name.startswith(document_id)
    assert "notes" not in storage_path.name

    deleted = client.delete(f"/api/documents/{document_id}", headers={"X-CSRF-Token": token})

    assert deleted.status_code == 200
    assert not storage_path.exists()


def test_missing_document_source_file_returns_json_404(client):
    token = login(client, uid="missing-source-user")
    upload = upload_document(client, token, "This file will be removed.")
    document = upload.get_json()["document"]

    db = db_session()
    saved = db.get(Document, document["id"])
    Path(saved.storage_path).unlink()

    response = client.get(document["url"])

    assert response.status_code == 404
    assert response.is_json
    assert response.get_json()["error"] == "Document source file is unavailable."


def test_user_cannot_delete_another_users_document_file(client):
    token_a = login(client, uid="file-owner-a", email="a@example.com")
    upload = upload_document(client, token_a, "User A owns this file.")
    document_id = upload.get_json()["document"]["id"]

    db = db_session()
    document = db.get(Document, document_id)
    storage_path = Path(document.storage_path)

    token_b = login(client, uid="file-owner-b", email="b@example.com")
    response = client.delete(f"/api/documents/{document_id}", headers={"X-CSRF-Token": token_b})

    assert response.status_code == 404
    assert storage_path.exists()
    assert db.get(Document, document_id) is not None
