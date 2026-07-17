from __future__ import annotations

import re

from evaluation.datasets import target_key


TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]+", re.IGNORECASE)
CITATION_RE = re.compile(r"\[\[cite:(\d+)\]\]")
STOPWORDS = {"about", "after", "also", "and", "are", "for", "from", "has", "have", "into", "its", "not", "of", "on", "or", "the", "that", "this", "to", "up", "use", "with", "you", "your", "was", "were", "will", "can"}


def safe_divide(numerator, denominator):
    return numerator / denominator if denominator else 0.0


def target_matches(target, chunk):
    if str(target.get("document_id") or "") != str(chunk.get("documentId") or chunk.get("document_id") or ""):
        return False
    if target.get("chunk_index") is None:
        return True
    result_index = chunk.get("chunkIndex") if "chunkIndex" in chunk else chunk.get("chunk_index")
    return int(target["chunk_index"]) == int(result_index)


def retrieval_metrics(retrieved_chunks, relevant_targets, top_k):
    retrieved = list(retrieved_chunks or [])[:top_k]
    targets = list(relevant_targets or [])
    if not targets:
        return {"applicable": False, "recall_at_k": None, "precision_at_k": None, "mrr": None, "relevant_retrieved": 0, "relevant_total": 0, "retrieved_count": len(retrieved), "first_relevant_rank": None}
    relevant_positions = [index for index, chunk in enumerate(retrieved, start=1) if any(target_matches(target, chunk) for target in targets)]
    unique_hits = {target_key(target) for target in targets if any(target_matches(target, chunk) for chunk in retrieved)}
    return {
        "applicable": True,
        "recall_at_k": safe_divide(len(unique_hits), len(targets)),
        "precision_at_k": safe_divide(len(relevant_positions), len(retrieved)),
        "mrr": 1.0 / relevant_positions[0] if relevant_positions else 0.0,
        "relevant_retrieved": len(unique_hits), "relevant_total": len(targets), "retrieved_count": len(retrieved),
        "first_relevant_rank": relevant_positions[0] if relevant_positions else None,
    }


def citation_metrics(citations, relevant_targets):
    citations = list(citations or [])
    correct = sum(1 for citation in citations if any(target_matches(target, citation) for target in relevant_targets or []))
    matched_targets = {target_key(target) for target in relevant_targets or [] if any(target_matches(target, citation) for citation in citations)}
    return {"citation_precision": safe_divide(correct, len(citations)), "citation_recall": safe_divide(len(matched_targets), len(relevant_targets or [])), "correct_citations": correct, "citation_count": len(citations)}


def answer_citation_metrics(answer, citations, relevant_targets):
    """Measure whether a generated answer cites the relevant retrieved source ids."""
    answer = str(answer or "").strip()
    targets = list(relevant_targets or [])
    if not answer or not targets:
        return {
            "evaluated": False,
            "citation_precision": None,
            "citation_recall": None,
            "citation_count": 0,
            "correct_citation_count": 0,
            "missing_citation": False,
            "invalid_citation_ids": [],
        }

    available = {
        str(citation.get("id") or citation.get("citation_id") or ""): citation
        for citation in citations or []
    }
    cited_ids = CITATION_RE.findall(answer)
    cited = [available[citation_id] for citation_id in cited_ids if citation_id in available]
    correct = sum(1 for citation in cited if any(target_matches(target, citation) for target in targets))
    matched_targets = {
        target_key(target)
        for target in targets
        if any(target_matches(target, citation) for citation in cited)
    }
    return {
        "evaluated": True,
        "citation_precision": safe_divide(correct, len(cited_ids)),
        "citation_recall": safe_divide(len(matched_targets), len(targets)),
        "citation_count": len(cited_ids),
        "correct_citation_count": correct,
        "missing_citation": not cited_ids,
        "invalid_citation_ids": [citation_id for citation_id in cited_ids if citation_id not in available],
    }


def negative_refusal_metrics(answer):
    answer = str(answer or "").strip()
    if not answer:
        return {"evaluated": False, "refusal_correct": None, "reason": "No answer was supplied."}
    normalized = " ".join(answer.lower().split())
    markers = (
        "not enough information",
        "cannot determine",
        "can't determine",
        "do not contain enough information",
        "khong du thong tin",
        "khong co du thong tin",
        "không đủ thông tin",
        "không có đủ thông tin",
    )
    return {"evaluated": True, "refusal_correct": any(marker in normalized for marker in markers)}


def content_tokens(text):
    return {token.lower() for token in TOKEN_RE.findall(str(text or "")) if token.lower() not in STOPWORDS and len(token) > 1}


def split_claims(answer):
    return [claim.strip() for claim in re.split(r"(?<=[.!?])\s+|\n+", CITATION_RE.sub("", str(answer or ""))) if claim.strip()]


def hallucination_metrics(answer, retrieved_chunks, citations):
    answer = str(answer or "").strip()
    if not answer:
        return {"evaluated": False, "reason": "No generated answer was supplied."}
    source_tokens = content_tokens(" ".join(str(chunk.get("content") or "") for chunk in retrieved_chunks or []))
    claims = [claim for claim in split_claims(answer) if len(content_tokens(claim)) >= 3]
    unsupported = []
    for claim in claims:
        tokens = content_tokens(claim)
        overlap = safe_divide(len(tokens & source_tokens), len(tokens))
        if overlap < 0.4:
            unsupported.append({"claim": claim, "token_overlap": round(overlap, 3)})
    valid_ids = {str(citation.get("id") or citation.get("citation_id") or "") for citation in citations or []}
    cited_ids = CITATION_RE.findall(answer)
    invalid_ids = [citation_id for citation_id in cited_ids if citation_id not in valid_ids]
    return {"evaluated": True, "claim_count": len(claims), "unsupported_claim_count": len(unsupported), "unsupported_claim_rate": safe_divide(len(unsupported), len(claims)), "unsupported_claims": unsupported, "cited_claim_count": len(cited_ids), "invalid_citation_ids": invalid_ids, "valid_answer_citation_rate": safe_divide(len(cited_ids) - len(invalid_ids), len(cited_ids))}
