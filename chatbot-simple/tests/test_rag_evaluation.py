from pathlib import Path
from types import SimpleNamespace

from evaluation.datasets import load_golden_dataset
from evaluation.metrics import citation_metrics, hallucination_metrics, retrieval_metrics
from evaluation.reports import write_reports
from evaluation.runner import evaluate_dataset
from evaluation.seed import seed_dataset_documents
from services.database import db_session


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
    )
    db = db_session()

    try:
        seed_dataset_documents(db, dataset, settings, dataset["default_user_id"])
        db.commit()
        report = evaluate_dataset(db, settings, dataset, dataset["default_user_id"])
        json_path, markdown_path = write_reports(report, tmp_path, "sample")
    finally:
        db.close()

    assert report["summary"]["recall_at_k"] == 1.0
    assert report["summary"]["mrr"] == 1.0
    assert json_path.exists()
    assert markdown_path.exists()
    assert "Recall@K" in markdown_path.read_text(encoding="utf-8")
