# RAG Evaluation

The evaluation framework measures the same user-scoped retrieval path used by chat: query embedding, `search_relevant_chunks`, and RAG citation formatting. It does not call a model provider. This keeps retrieval regressions deterministic and inexpensive; generated answers can be supplied separately for citation and heuristic faithfulness checks.

## Run The Sample

```powershell
cd chatbot-simple
python scripts/evaluate_rag.py `
  --dataset evaluation/datasets/rag_golden_sample.json `
  --seed `
  --database-url sqlite:///:memory: `
  --output-dir evaluation/reports
```

`--seed` creates the fixture documents listed by the dataset. Omit it when evaluating documents already indexed for an existing user:

```powershell
python scripts/evaluate_rag.py `
  --dataset path/to/team-golden.json `
  --user-id firebase-user-id `
  --top-k 5 `
  --output-dir evaluation/reports
```

Use `--answers-json answers.json` to assess generated answers. The file is a JSON object mapping case IDs to answer strings.

## Golden Dataset Schema

```json
{
  "version": "1.0",
  "name": "support-retrieval-v1",
  "default_user_id": "optional-fixture-user",
  "documents": [
    {
      "id": "fixture-document-id",
      "filename": "fixture.txt",
      "chunks": [{"chunk_index": 0, "content": "Fixture text."}]
    }
  ],
  "cases": [
    {
      "id": "unique-case-id",
      "query": "Question to retrieve for",
      "relevant_chunks": [
        {"document_id": "fixture-document-id", "chunk_index": 0}
      ],
      "answer": "Optional reference or generated answer [[cite:1]]."
    }
  ]
}
```

`documents` is optional and only used with `--seed`. For production datasets, set `document_id` to the persisted document ID from the application. A relevance target may omit `chunk_index` to mark any chunk in that document as relevant, although chunk-level labels produce more useful precision and citation scores.

## Metrics

- Recall@K: fraction of gold relevance targets retrieved within the first K chunks.
- Precision@K: fraction of retrieved chunks in the first K that are gold-relevant.
- MRR: reciprocal rank of the first gold-relevant chunk.
- Retrieval latency: embedding, search-only, and end-to-end retrieval timings per case; p50/p95 in the report summary.
- Citation correctness: precision and recall of RAG-produced citations against the gold relevance targets.
- Hallucination heuristic: flags answer sentences whose meaningful tokens have less than 40% overlap with retrieved content, and records citation IDs absent from the retrieved citation set.

The hallucination check is intentionally conservative and lexical. It is a triage signal, not a substitute for expert annotation or model-based factuality evaluation.

## Reports And Regression Use

Every run writes `<report-name>.json` for tooling and `<report-name>.md` for review. Keep a golden dataset alongside the documents or product area it represents, then compare reports in CI or release review. Start with focused high-value questions, include negative/distractor documents, and add a case whenever a retrieval or citation bug is found.
