"""Run dataset-driven retrieval, citation, and heuristic faithfulness evaluation."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, help="Path to a golden evaluation JSON dataset.")
    parser.add_argument("--user-id", help="User owning the indexed documents. Defaults to dataset.default_user_id.")
    parser.add_argument("--top-k", type=int, help="Override retrieval Top-K.")
    parser.add_argument("--answers-json", help="Optional JSON mapping case IDs to generated answers.")
    parser.add_argument("--seed", action="store_true", help="Seed dataset documents before evaluation (for fixture datasets only).")
    parser.add_argument("--database-url", help="Override DATABASE_URL, useful for isolated local runs.")
    parser.add_argument("--output-dir", default="evaluation/reports", help="Directory for JSON and Markdown reports.")
    parser.add_argument("--report-name", help="Output report basename. Defaults to the dataset name.")
    parser.add_argument(
        "--include-source-excerpts",
        action="store_true",
        help="Include raw source excerpts in the generated report (disabled by default).",
    )
    args = parser.parse_args()

    if args.database_url:
        os.environ["DATABASE_URL"] = args.database_url

    from dotenv import load_dotenv
    from flask import Flask
    from evaluation.datasets import load_answers, load_golden_dataset
    from evaluation.reports import write_reports
    from evaluation.runner import evaluate_dataset
    from evaluation.seed import seed_dataset_documents
    from services.app_config import load_settings
    from services.database import SessionLocal, db_session, init_database

    load_dotenv(PROJECT_ROOT / ".env", override=False)
    dataset = load_golden_dataset(args.dataset)
    user_id = str(args.user_id or dataset.get("default_user_id") or "").strip()
    if not user_id:
        parser.error("--user-id is required when the dataset has no default_user_id.")

    settings = load_settings(PROJECT_ROOT)
    if args.database_url:
        settings = replace(settings, database_url=args.database_url)
    app = Flask("rag_evaluation")
    init_database(app, settings.database_url)
    db = db_session()

    try:
        if args.seed:
            seed_dataset_documents(db, dataset, settings, user_id)
            db.commit()
        report = evaluate_dataset(
            db,
            settings,
            dataset,
            user_id,
            top_k=args.top_k,
            answers=load_answers(args.answers_json),
            include_source_excerpts=args.include_source_excerpts,
        )
        json_path, markdown_path = write_reports(
            report,
            args.output_dir,
            args.report_name or dataset.get("name") or "rag-evaluation",
        )
    finally:
        db.close()
        SessionLocal.remove()

    summary = report["summary"]
    print(f"Recall@K={summary['recall_at_k']:.2%}")
    print(f"Precision@K={summary['precision_at_k']:.2%}")
    print(f"MRR={summary['mrr']:.4f}")
    print(f"Retrieval p50={summary['retrieval_latency_p50_ms']:.2f} ms")
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {markdown_path}")


if __name__ == "__main__":
    main()
