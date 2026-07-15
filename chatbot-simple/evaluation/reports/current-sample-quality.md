# RAG Evaluation: rag-golden-sample

Generated: 2026-07-15T06:46:20.421436+00:00
Cases: 3 | Top-K: 5 | User: `rag-eval-sample-user`

## Summary

| Metric | Value |
| --- | ---: |
| Recall@K | 100.00% |
| Precision@K | 33.33% |
| MRR | 1.0000 |
| Citation precision | 33.33% |
| Citation recall | 100.00% |
| Retrieval p50 | 1.88 ms |
| Retrieval p95 | 4.78 ms |
| Unsupported-claim rate | 0.00% |
| Invalid answer citations | 0 |

## Cases

| Case | Recall@K | Precision@K | MRR | First relevant rank | Retrieval latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| password-reset-expiry | 100.00% | 25.00% | 1.0000 | 1 | 4.78 ms |
| retrieval-top-k | 100.00% | 25.00% | 1.0000 | 1 | 1.88 ms |
| citation-format | 100.00% | 50.00% | 1.0000 | 1 | 1.47 ms |

## Interpretation

Citation correctness scores whether the RAG citations point to golden-relevant chunks. Hallucination detection is a lexical-support heuristic: it flags answer claims with low token overlap against retrieved chunk content and should be reviewed alongside model-based evaluation for production decisions.
