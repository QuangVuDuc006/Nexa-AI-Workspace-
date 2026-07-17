from __future__ import annotations

import subprocess
from pathlib import Path
from time import perf_counter

from evaluation.metrics import answer_citation_metrics, citation_metrics, hallucination_metrics, negative_refusal_metrics, retrieval_metrics
from evaluation.reports import new_report
from services.rag.embedding_service import EmbeddingService
from services.rag.rag_context_builder import format_context_result
from services.rag.vector_store import search_relevant_chunks


def current_git_commit():
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            text=True,
            capture_output=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def evaluate_dataset(db, settings, dataset, user_id, *, top_k=None, answers=None, include_source_excerpts=False):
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
        results = search_relevant_chunks(
            db,
            user_id,
            query_embedding,
            resolved_top_k,
            query_text=query,
            retrieval_mode=getattr(settings, "rag_retrieval_mode", "vector"),
            candidate_k=getattr(settings, "rag_candidate_k", resolved_top_k),
            semantic_weight=getattr(settings, "rag_hybrid_semantic_weight", 0.65),
            min_relevance_score=getattr(settings, "rag_min_relevance_score", 0.0),
        )
        search_ms = (perf_counter() - search_started) * 1000
        context = format_context_result(results)
        end_to_end_ms = (perf_counter() - total_started) * 1000
        metrics = retrieval_metrics(context["chunks"], case["relevant_chunks"], resolved_top_k)
        answer = answers.get(case["id"], case.get("answer", ""))
        if case.get("answerable", True):
            metrics.update(citation_metrics(context["citations"], case["relevant_chunks"]))
        else:
            metrics.update({"citation_precision": None, "citation_recall": None, "correct_citations": 0, "citation_count": len(context["citations"])})

        cases.append({
            "id": case["id"],
            "query": query,
            "category": str(case.get("category") or "uncategorized"),
            "answerable": bool(case.get("answerable", True)),
            "expected_targets": case["relevant_chunks"],
            "retrieved_chunks": [
                {
                    "document_id": chunk["documentId"],
                    "chunk_index": chunk["chunkIndex"],
                    "score": round(float(chunk["score"]), 6),
                }
                for chunk in context["chunks"]
            ],
            "citations": [
                {
                    key: value
                    for key, value in citation.items()
                    if include_source_excerpts or key not in {"sourceExcerpt", "source_excerpt"}
                }
                for citation in context["citations"]
            ],
            "latency": {
                "embedding_ms": round(embedding_ms, 4),
                "search_ms": round(search_ms, 4),
                "end_to_end_ms": round(end_to_end_ms, 4),
            },
            "metrics": metrics,
            "answer_citation": answer_citation_metrics(answer, context["citations"], case["relevant_chunks"]),
            "hallucination": hallucination_metrics(answer, context["chunks"], context["citations"]),
            "negative_case": negative_refusal_metrics(answer) if not case.get("answerable", True) else {"evaluated": False, "refusal_correct": None, "reason": "Not a negative case."},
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
            "embedding_dimensions": getattr(settings, "embedding_dimensions", None),
            "retrieval_mode": getattr(settings, "rag_retrieval_mode", "vector"),
            "candidate_k": getattr(settings, "rag_candidate_k", resolved_top_k),
            "hybrid_semantic_weight": getattr(settings, "rag_hybrid_semantic_weight", 0.65),
            "min_relevance_score": getattr(settings, "rag_min_relevance_score", 0.0),
            "evaluation_mode": "semantic" if getattr(settings, "embedding_provider", "local") != "local" else "deterministic_local",
            "git_commit": current_git_commit(),
            "include_source_excerpts": bool(include_source_excerpts),
        },
    )
