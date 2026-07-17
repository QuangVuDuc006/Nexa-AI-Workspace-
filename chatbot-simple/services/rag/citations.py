from __future__ import annotations

import re


VALID_CITATION_MARKER_RE = re.compile(r"\[\[cite:([1-9]\d*)\]\]")
CITATION_LIKE_MARKER_RE = re.compile(r"\[{1,2}(?:cite|source)\s*:[^\]\r\n]{0,64}\]{1,2}", re.IGNORECASE)
INCOMPLETE_CITATION_MARKER_RE = re.compile(
    r"\[\[(?:cite|source)\s*:\s*[^\s\[\],.;:!?\]]{1,32}(?=\s|[,.;:!?)]|$)",
    re.IGNORECASE,
)
BARE_NUMERIC_MARKER_RE = re.compile(r"(?<!\[)\[(\d+)\](?!\])")
CITATION_CLUSTER_RE = re.compile(
    r"\[\[cite:[1-9]\d*\]\](?:[ \t]*(?:[,;][ \t]*)?\[\[cite:[1-9]\d*\]\])+"
)
TOKEN_RE = re.compile(r"[\w'-]+", re.UNICODE)


def citation_id(citation):
    value = citation.get("id") or citation.get("citation_id") or citation.get("citationId") or citation.get("index")
    value = str(value or "").strip()
    return value if value.isdecimal() and int(value) > 0 else ""


def citation_score(citation):
    try:
        return float(citation.get("score") or 0)
    except (TypeError, ValueError):
        return 0.0


def citation_document_id(citation):
    return str(citation.get("document_id") or citation.get("documentId") or "").strip()


def citation_chunk_id(citation):
    return str(citation.get("chunk_id") or citation.get("chunkId") or "").strip()


def citation_page(citation):
    value = citation.get("page_number")
    if value is None:
        value = citation.get("pageNumber")
    return str(value) if value is not None else ""


def citation_range(citation):
    start = citation.get("start_char")
    end = citation.get("end_char")
    if start is None:
        start = citation.get("startChar")
    if end is None:
        end = citation.get("endChar")
    try:
        start = int(start)
        end = int(end)
    except (TypeError, ValueError):
        return None
    return (start, end) if end > start else None


def citation_excerpt_tokens(citation):
    excerpt = citation.get("source_excerpt") or citation.get("sourceExcerpt") or ""
    return {token.lower() for token in TOKEN_RE.findall(str(excerpt))}


def strongly_overlaps(left, right):
    document_id = citation_document_id(left)
    if not document_id or document_id != citation_document_id(right):
        return False

    left_page = citation_page(left)
    right_page = citation_page(right)
    if left_page != right_page:
        return False

    left_range = citation_range(left)
    right_range = citation_range(right)
    if left_range and right_range:
        overlap = max(0, min(left_range[1], right_range[1]) - max(left_range[0], right_range[0]))
        shorter = min(left_range[1] - left_range[0], right_range[1] - right_range[0])
        return bool(shorter and overlap / shorter >= 0.8)

    left_tokens = citation_excerpt_tokens(left)
    right_tokens = citation_excerpt_tokens(right)
    shorter = min(len(left_tokens), len(right_tokens))
    return shorter >= 5 and len(left_tokens & right_tokens) / shorter >= 0.8


def duplicate_citations(left, right):
    left_id = citation_id(left)
    if left_id and left_id == citation_id(right):
        return True
    document_id = citation_document_id(left)
    if not document_id or document_id != citation_document_id(right):
        return False
    chunk_id = citation_chunk_id(left)
    if chunk_id and chunk_id == citation_chunk_id(right):
        return True
    return strongly_overlaps(left, right)


def build_available_citations(citations):
    available = {}
    for citation in citations or []:
        if not isinstance(citation, dict):
            continue
        marker_id = citation_id(citation)
        if marker_id and (
            marker_id not in available or citation_score(citation) > citation_score(available[marker_id])
        ):
            available[marker_id] = citation
    return available


def collapse_citation_cluster(match, available):
    marker_ids = VALID_CITATION_MARKER_RE.findall(match.group(0))
    selected = []

    for marker_id in marker_ids:
        citation = available.get(marker_id)
        if not citation or marker_id in selected:
            continue
        if any(duplicate_citations(citation, available[selected_id]) for selected_id in selected):
            continue
        selected.append(marker_id)

    return " ".join(f"[[cite:{marker_id}]]" for marker_id in selected)


def select_cited_sources(reply, retrieved_citations):
    """Return a sanitized reply and only the retrieved sources it actually cites."""
    text = str(reply or "")
    available = build_available_citations(retrieved_citations)

    def validate_marker(match):
        canonical = VALID_CITATION_MARKER_RE.fullmatch(match.group(0))
        if not canonical:
            return ""
        marker_id = canonical.group(1)
        return match.group(0) if marker_id in available else ""

    text = CITATION_LIKE_MARKER_RE.sub(validate_marker, text)
    text = INCOMPLETE_CITATION_MARKER_RE.sub("", text)
    if available:
        text = BARE_NUMERIC_MARKER_RE.sub("", text)
    text = CITATION_CLUSTER_RE.sub(lambda match: collapse_citation_cluster(match, available), text)
    text = re.sub(r"[ \t]+([,.;:!?])", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+(?=\n|$)", "", text)

    used_ids = []
    for marker_id in VALID_CITATION_MARKER_RE.findall(text):
        if marker_id in available and marker_id not in used_ids:
            used_ids.append(marker_id)

    return text, [available[marker_id] for marker_id in used_ids]
