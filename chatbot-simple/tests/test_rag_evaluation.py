from pathlib import Path
from types import SimpleNamespace

import pytest

from evaluation.datasets import GoldenDatasetError, load_golden_dataset, validate_dataset
from evaluation.metrics import answer_citation_metrics, citation_metrics, hallucination_metrics, negative_refusal_metrics, retrieval_metrics
from evaluation.reports import write_reports
from evaluation.runner import evaluate_dataset
from evaluation.seed import seed_dataset_documents
from services.database import db_session
from services.rag.vector_store import hybrid_rerank


def test_retrieval_metrics_calculate_recall_precision_and_mrr():
    retrieved = [
        {"documentId": "doc-noise", "chunkIndex": 0},
        {"documentId": "doc-answer", "chunkIndex": 2},
    ]
    targets = [{"document_id": "doc-answer", "chunk_index": 2}]

    metrics = retrieval_metrics(retrieved, targets, top_k=2)

    assert metrics["recall_at_k"] == 1.0
    assert metrics["precision_at_k"] == 0.5
    assert metrics["mrr"] == 0.5
    assert metrics["first_relevant_rank"] == 2


def test_metrics_handle_empty_results_multiple_targets_and_negative_cases():
    positive = retrieval_metrics([], [{"document_id": "doc-1", "chunk_index": 0}, {"document_id": "doc-2", "chunk_index": 1}], top_k=5)
    negative = retrieval_metrics([{"documentId": "noise", "chunkIndex": 0}], [], top_k=5)

    assert positive["recall_at_k"] == 0.0
    assert positive["mrr"] == 0.0
    assert negative["applicable"] is False
    assert negative["recall_at_k"] is None
    assert negative_refusal_metrics("The uploaded documents do not contain enough information.")["refusal_correct"] is True
    assert negative_refusal_metrics("Tài liệu đã tải lên không có đủ thông tin để trả lời.")["refusal_correct"] is True
    assert negative_refusal_metrics("This is definitely true.")["refusal_correct"] is False


def test_dataset_rejects_malformed_and_negative_cases_with_targets():
    with pytest.raises(GoldenDatasetError):
        validate_dataset({"cases": [{"id": "bad", "query": "q", "answerable": False, "relevant_chunks": [{"document_id": "doc"}]}]})
    with pytest.raises(GoldenDatasetError):
        validate_dataset({"cases": [{"id": "bad", "query": "", "relevant_chunks": []}]})


def test_citation_and_hallucination_heuristics_flag_invalid_evidence():
    citations = [{"id": "1", "documentId": "doc-answer", "chunkIndex": 0}]
    targets = [{"document_id": "doc-answer", "chunk_index": 0}]

    citation = citation_metrics(citations, targets)
    hallucination = hallucination_metrics(
        "The reset link expires after 15 minutes [[cite:1]]. The company operates on Mars [[cite:9]].",
        [{"content": "Password reset links expire after 15 minutes."}],
        citations,
    )

    assert citation["citation_precision"] == 1.0
    assert hallucination["unsupported_claim_count"] == 1
    assert hallucination["invalid_citation_ids"] == ["9"]


def test_answer_citation_metrics_require_relevant_markers_for_generated_answers():
    citations = [
        {"id": "1", "documentId": "doc-answer", "chunkIndex": 0},
        {"id": "2", "documentId": "doc-noise", "chunkIndex": 0},
    ]
    targets = [{"document_id": "doc-answer", "chunk_index": 0}]
    aligned = answer_citation_metrics("The answer is supported [[cite:1]].", citations, targets)
    missing = answer_citation_metrics("The answer is supported.", citations, targets)
    incorrect = answer_citation_metrics("The answer is supported [[cite:2]].", citations, targets)

    assert aligned["citation_precision"] == 1.0
    assert aligned["citation_recall"] == 1.0
    assert missing["missing_citation"] is True
    assert incorrect["citation_precision"] == 0.0


def test_hybrid_reranking_promotes_lexically_supported_candidate_and_filters_weak_results():
    candidates = [
        {"chunk": SimpleNamespace(id="generic", chunk_index=0, content="A generic vector-near paragraph."), "score": 0.90},
        {"chunk": SimpleNamespace(id="refund", chunk_index=1, content="Refund requests are reviewed within seven calendar days."), "score": 0.65},
    ]
    ranked = hybrid_rerank(
        "How long is the refund review?",
        candidates,
        semantic_weight=0.65,
        min_relevance_score=0.08,
    )
    weak = hybrid_rerank(
        "unmatched terms",
        [{"chunk": SimpleNamespace(id="weak", chunk_index=0, content="unrelated"), "score": 0.03}],
        semantic_weight=1.0,
        min_relevance_score=0.08,
    )

    assert ranked[0]["chunk"].id == "refund"
    assert ranked[0]["lexical_score"] == 1.0
    assert weak == []


def test_sample_dataset_runs_and_writes_json_and_markdown_reports(client, tmp_path):
    dataset = load_golden_dataset(
        Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "rag_golden_sample.json"
    )
    settings = SimpleNamespace(
        rag_top_k=5,
        vector_store="simple",
        embedding_provider="local",
        embedding_model="local-hash-embedding",
        embedding_api_key="",
        embedding_dimensions=256,
        ai_request_timeout=30,
        rag_retrieval_mode="hybrid",
        rag_candidate_k=20,
        rag_hybrid_semantic_weight=0.65,
        rag_min_relevance_score=0.08,
    )
    db = db_session()

    try:
        seed_dataset_documents(db, dataset, settings, dataset["default_user_id"])
        db.commit()
        report = evaluate_dataset(db, settings, dataset, dataset["default_user_id"])
        json_path, markdown_path = write_reports(report, tmp_path, "sample")
    finally:
        db.close()

    assert report["summary"]["case_count"] == 34
    assert report["configuration"]["evaluation_mode"] == "deterministic_local"
    assert report["summary"]["negative_refusal_accuracy"] == 1.0
    assert report["summary"]["unsupported_claim_rate"] == 0.0
    assert report["summary"]["answer_cases_evaluated"] == 0
    assert json_path.exists()
    assert markdown_path.exists()
    assert "Recall@K" in markdown_path.read_text(encoding="utf-8")


def test_reports_exclude_source_excerpts_by_default_and_preserve_opt_in(tmp_path):
    report = {
        "dataset": {"name": "sample"},
        "generated_at": "2026-01-01T00:00:00Z",
        "configuration": {"top_k": 1, "user_id": "user"},
        "summary": {
            "case_count": 1, "recall_at_k": 1, "precision_at_k": 1, "mrr": 1,
            "citation_precision": 1, "citation_recall": 1, "negative_refusal_accuracy": 0,
            "negative_cases_evaluated": 0, "retrieval_latency_p50_ms": 0,
            "retrieval_latency_p95_ms": 0, "unsupported_claim_rate": 0,
            "invalid_answer_citation_count": 0,
            "failed_case_count": 0,
            "answer_citation_precision": 0,
            "answer_citation_recall": 0,
            "answer_citation_cases_evaluated": 0,
            "answers_missing_citations": 0,
        },
        "cases": [{
            "id": "case", "metrics": {"recall_at_k": 1, "precision_at_k": 1, "mrr": 1, "first_relevant_rank": 1},
            "latency": {"end_to_end_ms": 0}, "citations": [{"sourceExcerpt": "secret source text"}],
        }],
    }
    json_path, _markdown_path = write_reports(report, tmp_path, "sample")
    assert "secret source text" not in json_path.read_text(encoding="utf-8")
    report["configuration"]["include_source_excerpts"] = True
    opted_in_path, _markdown_path = write_reports(report, tmp_path, "sample-opt-in")
    assert "secret source text" in opted_in_path.read_text(encoding="utf-8")
