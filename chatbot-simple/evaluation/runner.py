from __future__ import annotations

from time import perf_counter

from evaluation.metrics import citation_metrics, hallucination_metrics, retrieval_metrics
from evaluation.reports import new_report
from services.rag.embedding_service import EmbeddingService
from services.rag.rag_context_builder import format_context_result
from services.rag.vector_store import search_relevant_chunks


def evaluate_dataset(db, settings, dataset, user_id, *, top_k=None, answers=None):
    answers = answers or {}
    resolved_top_k = max(1, min(int(top_k or getattr(settings, "rag_top_k", 5)), 20))
    embedding_service = EmbeddingService.from_settings(settings)
    cases = []

    for case in dataset["cases"]:
        query = case["query"]
        total_started = perf_counter()
        embedding_started = perf_counter()
        query_embedding = embedding_service.create_embedding(query)
        embedding_ms = (perf_counter() - embedding_started) * 1000
        search_started = perf_counter()
        results = search_relevant_chunks(db, user_id, query_embedding, resolved_top_k)
        search_ms = (perf_counter() - search_started) * 1000
        context = format_context_result(results)
        end_to_end_ms = (perf_counter() - total_started) * 1000
        metrics = retrieval_metrics(context["chunks"], case["relevant_chunks"], resolved_top_k)
        metrics.update(citation_metrics(context["citations"], case["relevant_chunks"]))
        answer = answers.get(case["id"], case.get("answer", ""))

        cases.append({
            "id": case["id"],
            "query": query,
            "expected_targets": case["relevant_chunks"],
            "retrieved_chunks": [
                {
                    "document_id": chunk["documentId"],
                    "chunk_index": chunk["chunkIndex"],
                    "score": round(float(chunk["score"]), 6),
                }
                for chunk in context["chunks"]
            ],
            "citations": context["citations"],
            "latency": {
                "embedding_ms": round(embedding_ms, 4),
                "search_ms": round(search_ms, 4),
                "end_to_end_ms": round(end_to_end_ms, 4),
            },
            "metrics": metrics,
            "hallucination": hallucination_metrics(answer, context["chunks"], context["citations"]),
        })

    bind = db.get_bind()
    return new_report(
        dataset,
        user_id,
        resolved_top_k,
        cases,
        configuration={
            "database_dialect": bind.dialect.name if bind is not None else "",
            "vector_store": getattr(settings, "vector_store", ""),
            "embedding_provider": getattr(settings, "embedding_provider", ""),
            "embedding_model": getattr(settings, "embedding_model", ""),
        },
    )
