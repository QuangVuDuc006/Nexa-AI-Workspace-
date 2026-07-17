"""Concurrent, user-scoped chat context preparation for synchronous Flask routes."""

from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from sqlalchemy import update

from services.ai.context_builder import build_conversation_context, build_conversation_messages, load_conversation_history
from services.database import Document, SessionLocal, db_session, utc_now
from services.memory_service import get_memory_context, maybe_run_auto_memory
from services.rag.rag_context_builder import build_rag_context


logger = logging.getLogger(__name__)


def worker_count(name, default, minimum=1):
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


# Bounded pools prevent request bursts from creating unbounded database work.
_context_executor = ThreadPoolExecutor(
    max_workers=worker_count("CHAT_CONTEXT_WORKERS", 6),
    thread_name_prefix="chat-context",
)
_background_executor = ThreadPoolExecutor(
    max_workers=worker_count("CHAT_BACKGROUND_WORKERS", 2),
    thread_name_prefix="chat-background",
)


def _with_session(callback, *args, **kwargs):
    session = db_session()
    try:
        return callback(*args, db=session, **kwargs)
    finally:
        session.close()
        # scoped_session state is thread-local; remove it in the worker that owns it.
        SessionLocal.remove()


def _load_history(conversation_id, user_id, max_messages):
    return _with_session(load_conversation_history, conversation_id, max_messages, user_id=user_id)


def _load_memory(user_id):
    return _with_session(get_memory_context, user_id)


def _load_rag(user_id, user_message, settings, document_ids, conversation_id):
    return _with_session(
        build_rag_context,
        user_id,
        user_message,
        settings=settings,
        document_ids=document_ids,
        conversation_id=conversation_id,
    )


def merge_explicit_memory(memory_context, explicit_memory_value):
    if not explicit_memory_value:
        return memory_context

    merged = dict(memory_context or {})
    merged["personalization_text"] = str(merged.get("personalization_text") or "")
    merged["memories"] = [explicit_memory_value, *(merged.get("memories") or [])]
    return merged


def mark_retrieved_documents_used(db, user_id, rag_context):
    document_ids = {
        str(chunk.get("documentId") or "").strip()
        for chunk in (rag_context or {}).get("chunks", [])
        if str(chunk.get("documentId") or "").strip()
    }

    if document_ids:
        db.execute(
            update(Document)
            .where(Document.user_id == user_id, Document.id.in_(document_ids))
            .values(last_used_at=utc_now())
        )


def compose_loaded_context(
    *,
    db,
    user_id,
    conversation_id,
    user_message,
    history_context,
    memory_context,
    rag_context,
):
    mark_retrieved_documents_used(db, user_id, rag_context)
    return {
        "messages": build_conversation_messages(
            conversation_id,
            user_message,
            db=db,
            user_id=user_id,
            rag_context_text=(rag_context or {}).get("context_text", ""),
            history_context=history_context,
            memory_context=memory_context,
        ),
        # Kept for internal compatibility with existing context-size diagnostics; providers receive messages above.
        "context_message": build_conversation_context(
            conversation_id,
            user_message,
            db=db,
            user_id=user_id,
            rag_context_text=(rag_context or {}).get("context_text", ""),
            history_context=history_context,
            memory_context=memory_context,
        ),
        "rag_context": rag_context,
    }


def build_chat_context(
    *,
    db,
    user_id,
    conversation_id,
    user_message,
    settings,
    document_ids=None,
    explicit_memory_value="",
    max_messages=12,
):
    """Fetch independent context sources concurrently, then preserve prompt ordering."""
    started_at = perf_counter()
    history_future = _context_executor.submit(_load_history, conversation_id, user_id, max_messages)
    memory_future = _context_executor.submit(_load_memory, user_id)
    rag_future = _context_executor.submit(
        _load_rag,
        user_id,
        user_message,
        settings,
        document_ids or [],
        conversation_id,
    )

    history_context = history_future.result()
    memory_context = merge_explicit_memory(memory_future.result(), explicit_memory_value)
    rag_context = rag_future.result()
    result = compose_loaded_context(
        db=db,
        user_id=user_id,
        conversation_id=conversation_id,
        user_message=user_message,
        history_context=history_context,
        memory_context=memory_context,
        rag_context=rag_context,
    )
    logger.info(
        "chat context prepared",
        extra={
            "conversation_id": conversation_id,
            "duration_ms": round((perf_counter() - started_at) * 1000, 2),
            "rag_chunk_count": len(rag_context.get("chunks", [])),
        },
    )
    return result


def build_chat_context_serial(
    *,
    db,
    user_id,
    conversation_id,
    user_message,
    settings,
    document_ids=None,
    explicit_memory_value="",
    max_messages=12,
):
    """Baseline equivalent used only by the local latency benchmark."""
    history_context = _load_history(conversation_id, user_id, max_messages)
    memory_context = merge_explicit_memory(_load_memory(user_id), explicit_memory_value)
    rag_context = _load_rag(user_id, user_message, settings, document_ids or [], conversation_id)
    return compose_loaded_context(
        db=db,
        user_id=user_id,
        conversation_id=conversation_id,
        user_message=user_message,
        history_context=history_context,
        memory_context=memory_context,
        rag_context=rag_context,
    )


def schedule_auto_memory(user_id):
    """Keep automatic-memory analysis out of the synchronous first-token path."""
    def worker():
        try:
            _with_session(maybe_run_auto_memory, user_id)
        except Exception as error:  # pragma: no cover - defensive background logging
            logger.warning(
                "automatic memory update failed",
                extra={"user_id": user_id, "error_category": type(error).__name__},
            )

    _background_executor.submit(worker)
