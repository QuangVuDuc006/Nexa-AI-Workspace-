from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def rounded(value):
    return round(float(value or 0), 4)


def markdown_report(report):
    summary = report["summary"]
    lines = [
        f"# RAG Evaluation: {report['dataset']['name']}",
        "",
        f"Generated: {report['generated_at']}",
        f"Cases: {summary['case_count']} | Top-K: {report['configuration']['top_k']} | User: `{report['configuration']['user_id']}`",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Recall@K | {summary['recall_at_k']:.2%} |",
        f"| Precision@K | {summary['precision_at_k']:.2%} |",
        f"| MRR | {summary['mrr']:.4f} |",
        f"| Citation precision | {summary['citation_precision']:.2%} |",
        f"| Citation recall | {summary['citation_recall']:.2%} |",
        f"| Retrieval p50 | {summary['retrieval_latency_p50_ms']:.2f} ms |",
        f"| Retrieval p95 | {summary['retrieval_latency_p95_ms']:.2f} ms |",
        f"| Unsupported-claim rate | {summary['unsupported_claim_rate']:.2%} |",
        f"| Invalid answer citations | {summary['invalid_answer_citation_count']} |",
        "",
        "## Cases",
        "",
        "| Case | Recall@K | Precision@K | MRR | First relevant rank | Retrieval latency |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]

    for case in report["cases"]:
        metrics = case["metrics"]
        lines.append(
            f"| {case['id']} | {metrics['recall_at_k']:.2%} | {metrics['precision_at_k']:.2%} | "
            f"{metrics['mrr']:.4f} | {metrics['first_relevant_rank'] or '-'} | {case['latency']['end_to_end_ms']:.2f} ms |"
        )

    lines.extend([
        "",
        "## Interpretation",
        "",
        "Citation correctness scores whether the RAG citations point to golden-relevant chunks. "
        "Hallucination detection is a lexical-support heuristic: it flags answer claims with low token overlap "
        "against retrieved chunk content and should be reviewed alongside model-based evaluation for production decisions.",
        "",
    ])
    return "\n".join(lines)


def write_reports(report, output_dir, report_name):
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(character if character.isalnum() or character in "-_" else "-" for character in report_name)
    json_path = directory / f"{safe_name}.json"
    markdown_path = directory / f"{safe_name}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(markdown_report(report), encoding="utf-8")
    return json_path, markdown_path


def new_report(dataset, user_id, top_k, cases, configuration=None):
    latencies = sorted(case["latency"]["end_to_end_ms"] for case in cases)

    def average(name, group="metrics"):
        return sum(float(case[group].get(name, 0) or 0) for case in cases) / len(cases) if cases else 0.0

    evaluated_hallucinations = [case["hallucination"] for case in cases if case["hallucination"].get("evaluated")]
    unsupported = sum(item.get("unsupported_claim_count", 0) for item in evaluated_hallucinations)
    claims = sum(item.get("claim_count", 0) for item in evaluated_hallucinations)
    invalid_citations = sum(len(item.get("invalid_citation_ids", [])) for item in evaluated_hallucinations)
    p95_index = min(len(latencies) - 1, max(0, round((len(latencies) - 1) * 0.95))) if latencies else 0

    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "name": str(dataset.get("name") or "unnamed"),
            "version": str(dataset.get("version") or "1"),
        },
        "configuration": {"user_id": user_id, "top_k": top_k, **(configuration or {})},
        "summary": {
            "case_count": len(cases),
            "recall_at_k": rounded(average("recall_at_k")),
            "precision_at_k": rounded(average("precision_at_k")),
            "mrr": rounded(average("mrr")),
            "citation_precision": rounded(average("citation_precision")),
            "citation_recall": rounded(average("citation_recall")),
            "retrieval_latency_p50_ms": rounded(latencies[len(latencies) // 2] if latencies else 0),
            "retrieval_latency_p95_ms": rounded(latencies[p95_index] if latencies else 0),
            "unsupported_claim_rate": rounded(unsupported / claims if claims else 0.0),
            "invalid_answer_citation_count": invalid_citations,
            "answer_cases_evaluated": len(evaluated_hallucinations),
        },
        "cases": cases,
    }
