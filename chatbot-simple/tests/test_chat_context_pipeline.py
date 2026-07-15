import time
from types import SimpleNamespace

from services import chat_context_pipeline
from services.database import SessionLocal, db_session


def test_parallel_context_loading_reduces_preparation_latency(client, monkeypatch):
    delay_seconds = 0.12

    def slow_history(*_args, **_kwargs):
        time.sleep(delay_seconds)
        return {"summary": "", "rendered_messages": []}

    def slow_memory(*_args, **_kwargs):
        time.sleep(delay_seconds)
        return {"personalization_text": "", "memories": []}

    def slow_rag(*_args, **_kwargs):
        time.sleep(delay_seconds)
        return {"context_text": "", "chunks": [], "citations": [], "diagnostics": []}

    monkeypatch.setattr(chat_context_pipeline, "_load_history", slow_history)
    monkeypatch.setattr(chat_context_pipeline, "_load_memory", slow_memory)
    monkeypatch.setattr(chat_context_pipeline, "_load_rag", slow_rag)

    db = db_session()
    common = {
        "db": db,
        "user_id": "pipeline-user",
        "conversation_id": "pipeline-conversation",
        "user_message": "Explain concurrent loading.",
        "settings": SimpleNamespace(rag_enabled=True),
    }

    try:
        serial_started = time.perf_counter()
        serial = chat_context_pipeline.build_chat_context_serial(**common)
        serial_elapsed = time.perf_counter() - serial_started

        parallel_started = time.perf_counter()
        parallel = chat_context_pipeline.build_chat_context(**common)
        parallel_elapsed = time.perf_counter() - parallel_started

        assert parallel["context_message"] == serial["context_message"]
        assert parallel["rag_context"] == serial["rag_context"]
        assert serial_elapsed >= delay_seconds * 2.5
        assert parallel_elapsed < delay_seconds * 1.8
        assert parallel_elapsed < serial_elapsed * 0.7
    finally:
        db.close()
        SessionLocal.remove()
