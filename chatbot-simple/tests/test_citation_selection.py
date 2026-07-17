from services.rag.citations import select_cited_sources


def citation(
    marker_id,
    document_id,
    *,
    chunk_id=None,
    page=None,
    score=0.5,
    start=0,
    end=100,
    excerpt="supporting source text",
):
    return {
        "id": str(marker_id),
        "citation_id": str(marker_id),
        "document_id": document_id,
        "documentId": document_id,
        "chunk_id": chunk_id or f"chunk-{marker_id}",
        "chunkId": chunk_id or f"chunk-{marker_id}",
        "filename": f"{document_id}.pdf",
        "page_number": page,
        "pageNumber": page,
        "start_char": start,
        "end_char": end,
        "source_excerpt": excerpt,
        "score": score,
    }


def test_simple_grounded_claim_keeps_only_its_relevant_citation():
    retrieved = [citation(1, "doc-a", score=0.4), citation(2, "doc-b", score=0.9)]

    reply, cited = select_cited_sources("The configured limit is ten. [[cite:2]]", retrieved)

    assert reply == "The configured limit is ten. [[cite:2]]"
    assert [item["id"] for item in cited] == ["2"]


def test_duplicate_chunks_collapse_without_replacing_the_first_model_marker():
    retrieved = [
        citation(1, "doc-a", page=7, score=0.4, start=0, end=120),
        citation(2, "doc-a", page=7, score=0.95, start=20, end=140),
    ]

    reply, cited = select_cited_sources("One grounded claim. [[cite:1]] [[cite:2]]", retrieved)

    assert reply == "One grounded claim. [[cite:1]]"
    assert [item["id"] for item in cited] == ["1"]


def test_single_model_marker_is_never_remapped_to_a_higher_scoring_duplicate():
    retrieved = [
        citation(1, "doc-a", score=0.5, start=0, end=100),
        citation(2, "doc-a", score=0.8, start=10, end=105),
    ]

    reply, cited = select_cited_sources("Supported here. [[cite:1]]", retrieved)

    assert reply == "Supported here. [[cite:1]]"
    assert [item["id"] for item in cited] == ["1"]


def test_repeated_text_on_different_pages_is_not_deduplicated():
    repeated = "shared lecture heading and footer repeated on every slide"
    retrieved = [
        citation(1, "doc-a", page=4, score=0.4, excerpt=repeated),
        citation(2, "doc-a", page=19, score=0.9, excerpt=repeated),
    ]

    reply, cited = select_cited_sources("Two page-specific facts. [[cite:1]] [[cite:2]]", retrieved)

    assert reply == "Two page-specific facts. [[cite:1]] [[cite:2]]"
    assert [item["page_number"] for item in cited] == [4, 19]


def test_model_marker_is_never_remapped_across_pdf_pages():
    repeated = "shared lecture heading and footer repeated on every slide"
    retrieved = [
        citation(1, "doc-a", page=6, score=0.2, excerpt=repeated),
        citation(2, "doc-a", page=54, score=0.99, excerpt=repeated),
    ]

    reply, cited = select_cited_sources("The cited fact appears here. [[cite:1]]", retrieved)

    assert reply == "The cited fact appears here. [[cite:1]]"
    assert [(item["id"], item["page_number"], item["chunk_id"]) for item in cited] == [
        ("1", 6, "chunk-1"),
    ]


def test_distinct_spans_on_the_same_page_are_not_deduplicated_by_excerpt_tokens():
    repeated = "requirements constraints outcomes measurements shared terminology"
    retrieved = [
        citation(1, "doc-a", page=7, start=0, end=100, excerpt=repeated),
        citation(2, "doc-a", page=7, start=300, end=400, excerpt=repeated),
    ]

    reply, cited = select_cited_sources("The page contains two facts. [[cite:1]] [[cite:2]]", retrieved)

    assert reply == "The page contains two facts. [[cite:1]] [[cite:2]]"
    assert [item["id"] for item in cited] == ["1", "2"]


def test_exact_chunk_duplicate_keeps_the_first_cited_identity():
    retrieved = [
        citation(1, "doc-a", chunk_id="chunk-shared", page=3, score=0.2),
        citation(2, "doc-a", chunk_id="chunk-shared", page=3, score=0.9),
    ]

    reply, cited = select_cited_sources("One fact. [[cite:1]] [[cite:2]]", retrieved)

    assert reply == "One fact. [[cite:1]]"
    assert [(item["id"], item["chunk_id"]) for item in cited] == [("1", "chunk-shared")]


def test_unused_retrieved_chunks_are_not_returned_as_citations():
    retrieved = [citation(1, "doc-a"), citation(2, "doc-b"), citation(3, "doc-c")]

    _reply, cited = select_cited_sources("Only this source is used. [[cite:1]]", retrieved)

    assert [item["id"] for item in cited] == ["1"]


def test_invalid_unknown_and_malformed_markers_are_discarded():
    retrieved = [citation(1, "doc-a")]

    reply, cited = select_cited_sources(
        "Unsupported claim [[cite:99]] [[cite:nope]] [[source:1]] [1]. Truncated [[cite:1",
        retrieved,
    )

    assert reply == "Unsupported claim. Truncated"
    assert cited == []


def test_general_non_rag_text_does_not_receive_citations():
    reply, cited = select_cited_sources("This is general background with item [1].", [])

    assert reply == "This is general background with item [1]."
    assert cited == []


def test_distinct_sources_for_one_claim_can_retain_multiple_citations():
    retrieved = [citation(1, "doc-a", score=0.9), citation(2, "doc-b", score=0.8)]

    reply, cited = select_cited_sources("Both reports agree. [[cite:1]] [[cite:2]]", retrieved)

    assert reply == "Both reports agree. [[cite:1]] [[cite:2]]"
    assert [item["id"] for item in cited] == ["1", "2"]


def test_distinct_pages_needed_for_one_claim_are_not_collapsed():
    retrieved = [
        citation(1, "doc-a", page=2, score=0.9, excerpt="requirements and constraints for the first stage"),
        citation(2, "doc-a", page=8, score=0.8, excerpt="outcomes and measurements for the final stage"),
    ]

    reply, cited = select_cited_sources("The process has two distinct stages. [[cite:1]] [[cite:2]]", retrieved)

    assert reply == "The process has two distinct stages. [[cite:1]] [[cite:2]]"
    assert [item["id"] for item in cited] == ["1", "2"]
