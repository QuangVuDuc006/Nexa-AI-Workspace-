from __future__ import annotations

import re

from evaluation.datasets import target_key


TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]+", re.IGNORECASE)
CITATION_RE = re.compile(r"\[\[cite:(\d+)\]\]")
STOPWORDS = {
    "about", "after", "also", "and", "are", "for", "from", "has", "have", "into", "its", "not", "of", "on",
    "or", "the", "that", "this", "to", "up", "use", "with", "you", "your", "was", "were", "will", "can",
}


def safe_divide(numerator, denominator):
    return numerator / denominator if denominator else 0.0


def retrieved_target_key(chunk):
    return target_key({
        "document_id": chunk.get("documentId") or chunk.get("document_id"),
        "chunk_index": chunk.get("chunkIndex") if "chunkIndex" in chunk else chunk.get("chunk_index"),
    })


def target_matches(target, chunk):
    target_document = str(target.get("document_id") or "")
    result_document = str(chunk.get("documentId") or chunk.get("document_id") or "")

    if target_document != result_document:
        return False

    if target.get("chunk_index") is None:
        return True

    result_index = chunk.get("chunkIndex") if "chunkIndex" in chunk else chunk.get("chunk_index")
    return int(target["chunk_index"]) == int(result_index)


def retrieval_metrics(retrieved_chunks, relevant_targets, top_k):
    retrieved = list(retrieved_chunks or [])[:top_k]
    targets = list(relevant_targets or [])
    relevant_positions = [
        index
        for index, chunk in enumerate(retrieved, start=1)
        if any(target_matches(target, chunk) for target in targets)
    ]
    unique_hits = {
        target_key(target)
        for target in targets
        if any(target_matches(target, chunk) for chunk in retrieved)
    }
    hit_count = len(relevant_positions)

    return {
        "recall_at_k": safe_divide(len(unique_hits), len(targets)),
        "precision_at_k": safe_divide(hit_count, len(retrieved)),
        "mrr": 1.0 / relevant_positions[0] if relevant_positions else 0.0,
        "relevant_retrieved": len(unique_hits),
        "relevant_total": len(targets),
        "retrieved_count": len(retrieved),
        "first_relevant_rank": relevant_positions[0] if relevant_positions else None,
    }


def citation_metrics(citations, relevant_targets):
    citations = list(citations or [])
    correct = sum(1 for citation in citations if any(target_matches(target, citation) for target in relevant_targets or []))
    matched_targets = {
        target_key(target)
        for target in relevant_targets or []
        if any(target_matches(target, citation) for citation in citations)
    }
    return {
        "citation_precision": safe_divide(correct, len(citations)),
        "citation_recall": safe_divide(len(matched_targets), len(relevant_targets or [])),
        "correct_citations": correct,
        "citation_count": len(citations),
    }


def content_tokens(text):
    return {
        token.lower()
        for token in TOKEN_RE.findall(str(text or ""))
        if token.lower() not in STOPWORDS and len(token) > 1
    }


def split_claims(answer):
    cleaned = CITATION_RE.sub("", str(answer or ""))
    return [claim.strip() for claim in re.split(r"(?<=[.!?])\s+|\n+", cleaned) if claim.strip()]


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

    return {
        "evaluated": True,
        "claim_count": len(claims),
        "unsupported_claim_count": len(unsupported),
        "unsupported_claim_rate": safe_divide(len(unsupported), len(claims)),
        "unsupported_claims": unsupported,
        "cited_claim_count": len(cited_ids),
        "invalid_citation_ids": invalid_ids,
        "valid_answer_citation_rate": safe_divide(len(cited_ids) - len(invalid_ids), len(cited_ids)),
    }
