from __future__ import annotations

from sqlalchemy import select

from services.database import Document, DocumentChunk, User, utc_now
from services.rag.embedding_service import EmbeddingService, serialize_embedding
from services.rag.vector_store import pgvector_enabled


def ensure_user(db, user_id):
    user = db.get(User, user_id)
    if user:
        return user

    user = User(
        id=user_id,
        email=f"{user_id}@evaluation.local",
        display_name="RAG evaluation",
        photo_url="",
        auth_provider="evaluation",
        is_admin=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(user)
    db.flush()
    return user


def seed_dataset_documents(db, dataset, settings, user_id):
    documents = dataset.get("documents") or []
    if not documents:
        return []

    ensure_user(db, user_id)
    embedding_service = EmbeddingService.from_settings(settings)
    seeded_ids = []

    for spec in documents:
        document_id = str(spec.get("id") or "").strip()
        chunks = spec.get("chunks") or []
        if not document_id or not chunks:
            raise ValueError("Seed documents need id and non-empty chunks fields.")

        document = db.get(Document, document_id)
        if document and document.user_id != user_id:
            raise ValueError(f"Seed document '{document_id}' belongs to another user.")
        if not document:
            document = Document(
                id=document_id,
                user_id=user_id,
                filename=str(spec.get("filename") or f"{document_id}.txt"),
                mime_type=str(spec.get("mime_type") or "text/plain"),
                size=sum(len(str(chunk.get("content") or "")) for chunk in chunks),
                storage_path="",
                created_at=utc_now(),
            )
            db.add(document)
            db.flush()

        for index, chunk_spec in enumerate(chunks):
            chunk_index = int(chunk_spec.get("chunk_index", index))
            chunk_id = f"{document_id}-chunk-{chunk_index}"
            if db.get(DocumentChunk, chunk_id):
                continue

            content = str(chunk_spec.get("content") or "").strip()
            embedding = embedding_service.create_embedding(content)
            db.add(DocumentChunk(
                id=chunk_id,
                document_id=document.id,
                user_id=user_id,
                chunk_index=chunk_index,
                content=content,
                embedding=serialize_embedding(embedding),
                embedding_vector=embedding if pgvector_enabled(db) else None,
                page_number=chunk_spec.get("page_number"),
                section_title=chunk_spec.get("section_title"),
                start_char=0,
                end_char=len(content),
                source_excerpt=content[:400],
                created_at=utc_now(),
            ))

        seeded_ids.append(document.id)

    db.flush()
    return seeded_ids
