from __future__ import annotations

import math
import os

from sqlalchemy import and_, bindparam, select, text

from services.database import Document, DocumentChunk, new_id, utc_now
from services.rag.embedding_service import EmbeddingError, parse_embedding_payload, serialize_embedding


DEFAULT_TOP_K = 5
MAX_TOP_K = 20


def cosine_similarity(left, right):
    if not left or not right or len(left) != len(right):
        return 0.0

    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))

    if left_norm <= 0 or right_norm <= 0:
        return 0.0

    return dot / (left_norm * right_norm)


def normalized_top_k(top_k, default=DEFAULT_TOP_K, maximum=MAX_TOP_K):
    return max(1, min(int(top_k or default), maximum))


def database_dialect_name(db):
    bind = db.get_bind()
    return bind.dialect.name if bind is not None else ""


def pgvector_enabled(db):
    vector_store = os.getenv("VECTOR_STORE", "pgvector").strip().lower()

    if vector_store in {"simple", "memory", "legacy", "python"}:
        return False

    return database_dialect_name(db) == "postgresql"


def vector_query_literal(embedding):
    return serialize_embedding(embedding)


def insert_chunk_embeddings(db, document_id, chunks, embeddings):
    if len(chunks) != len(embeddings):
        raise ValueError("Chunk and embedding counts must match.")

    records = []
    user_id = db.scalar(select(Document.user_id).where(Document.id == document_id))

    if not user_id:
        raise ValueError("Document does not exist for embedding insertion.")

    for chunk, embedding in zip(chunks, embeddings):
        vector = [float(item) for item in embedding]
        record = DocumentChunk(
            id=new_id("chunk"),
            document_id=document_id,
            user_id=user_id,
            chunk_index=int(chunk["chunk_index"]),
            content=str(chunk["content"] or ""),
            embedding=serialize_embedding(vector),
            embedding_vector=vector if pgvector_enabled(db) else None,
            page_number=chunk.get("page_number"),
            section_title=chunk.get("section_title"),
            start_char=chunk.get("start_char"),
            end_char=chunk.get("end_char"),
            source_excerpt=chunk.get("source_excerpt"),
            created_at=utc_now(),
        )
        db.add(record)
        records.append(record)

    db.flush()
    return records


def legacy_scored_document_chunks(db, user_id, query_embedding, document_ids=None):
    document_ids = [str(document_id) for document_id in (document_ids or []) if str(document_id or "").strip()]
    stmt = (
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(and_(Document.user_id == user_id, DocumentChunk.embedding != ""))
    )

    if document_ids:
        stmt = stmt.where(Document.id.in_(document_ids))

    scored = []

    for chunk, document in db.execute(stmt).all():
        try:
            chunk_embedding = parse_embedding_payload(chunk.embedding)
        except EmbeddingError:
            continue

        score = cosine_similarity(query_embedding, chunk_embedding)
        scored.append({
            "chunk": chunk,
            "document": document,
            "score": score,
        })

    return scored


def load_scored_chunk_rows(db, rows):
    chunk_ids = [row["chunk_id"] for row in rows]
    document_ids = [row["document_id"] for row in rows]

    if not chunk_ids:
        return []

    chunks = {
        chunk.id: chunk
        for chunk in db.scalars(select(DocumentChunk).where(DocumentChunk.id.in_(chunk_ids))).all()
    }
    documents = {
        document.id: document
        for document in db.scalars(select(Document).where(Document.id.in_(document_ids))).all()
    }
    results = []

    for row in rows:
        chunk = chunks.get(row["chunk_id"])
        document = documents.get(row["document_id"])

        if not chunk or not document:
            continue

        results.append({
            "chunk": chunk,
            "document": document,
            "score": float(row["score"] or 0.0),
        })

    return results


def pgvector_scored_document_chunks(db, user_id, query_embedding, top_k, document_ids=None, positive_only=False):
    top_k = normalized_top_k(top_k)
    document_ids = [str(document_id) for document_id in (document_ids or []) if str(document_id or "").strip()]
    query = vector_query_literal(query_embedding)
    where = [
        "c.user_id = :user_id",
        "c.embedding_vector IS NOT NULL",
    ]
    params = {
        "user_id": user_id,
        "query_embedding": query,
        "limit": top_k,
    }

    if document_ids:
        where.append("c.document_id IN :document_ids")
        params["document_ids"] = document_ids

    distance = "c.embedding_vector <=> CAST(:query_embedding AS vector)"
    stmt = text(
        f"""
        SELECT c.id AS chunk_id,
               c.document_id AS document_id,
               (1 - ({distance})) AS score
        FROM document_chunks c
        WHERE {" AND ".join(where)}
        ORDER BY {distance}, c.chunk_index
        LIMIT :limit
        """
    )

    if document_ids:
        stmt = stmt.bindparams(bindparam("document_ids", expanding=True))

    rows = [
        {
            "chunk_id": row.chunk_id,
            "document_id": row.document_id,
            "score": row.score,
        }
        for row in db.execute(stmt, params).all()
    ]
    results = load_scored_chunk_rows(db, rows)

    if positive_only:
        return [item for item in results if item["score"] > 0]

    return results


def scored_document_chunks(db, user_id, query_embedding, document_ids=None):
    if pgvector_enabled(db):
        return pgvector_scored_document_chunks(
            db,
            user_id,
            query_embedding,
            MAX_TOP_K,
            document_ids=document_ids,
            positive_only=False,
        )

    return legacy_scored_document_chunks(db, user_id, query_embedding, document_ids)


def search_relevant_chunks(db, user_id, query_embedding, top_k=DEFAULT_TOP_K, document_ids=None):
    top_k = normalized_top_k(top_k)

    if pgvector_enabled(db):
        return pgvector_scored_document_chunks(
            db,
            user_id,
            query_embedding,
            top_k,
            document_ids=document_ids,
            positive_only=True,
        )

    scored = [item for item in legacy_scored_document_chunks(db, user_id, query_embedding, document_ids) if item["score"] > 0]

    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:top_k]


def search_attached_document_chunks(
    db,
    user_id,
    query_embedding,
    document_ids,
    per_document_limit=DEFAULT_TOP_K,
    max_total=None,
    min_per_document=1,
):
    per_document_limit = max(1, min(int(per_document_limit or DEFAULT_TOP_K), 8))
    min_per_document = max(1, min(int(min_per_document or 1), per_document_limit))
    max_total = int(max_total) if max_total else None

    if max_total is not None:
        max_total = max(1, max_total)

    ordered_document_ids = []

    for document_id in document_ids or []:
        document_id = str(document_id or "").strip()

        if document_id and document_id not in ordered_document_ids:
            ordered_document_ids.append(document_id)

    if not ordered_document_ids:
        return []

    if pgvector_enabled(db):
        scored = []

        for document_id in ordered_document_ids:
            scored.extend(
                pgvector_scored_document_chunks(
                    db,
                    user_id,
                    query_embedding,
                    per_document_limit,
                    document_ids=[document_id],
                    positive_only=False,
                )
            )
    else:
        scored = legacy_scored_document_chunks(db, user_id, query_embedding, ordered_document_ids)

    by_document = {document_id: [] for document_id in ordered_document_ids}

    for item in scored:
        by_document.setdefault(item["document"].id, []).append(item)

    results = []
    selected_keys = set()

    def can_add():
        return max_total is None or len(results) < max_total

    def add_item(item):
        key = item["chunk"].id

        if key in selected_keys or not can_add():
            return False

        selected_keys.add(key)
        results.append(item)
        return True

    for document_id in ordered_document_ids:
        items = by_document.get(document_id, [])
        items.sort(key=lambda item: (-item["score"], item["chunk"].chunk_index))

        for item in items[:min_per_document]:
            if not add_item(item):
                break

    for offset in range(min_per_document, per_document_limit):
        added_any = False

        for document_id in ordered_document_ids:
            items = by_document.get(document_id, [])

            if offset >= len(items):
                continue

            if add_item(items[offset]):
                added_any = True

            if not can_add():
                return results

        if not added_any:
            break

    return results


class VectorStore:
    def __init__(self, db):
        self.db = db

    def insert_chunk_embeddings(self, document_id, chunks, embeddings):
        return insert_chunk_embeddings(self.db, document_id, chunks, embeddings)

    def search_relevant_chunks(self, user_id, query_embedding, top_k=DEFAULT_TOP_K):
        return search_relevant_chunks(self.db, user_id, query_embedding, top_k)
