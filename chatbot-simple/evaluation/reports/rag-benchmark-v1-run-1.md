# RAG Evaluation: rag-benchmark-v1

Generated: 2026-07-15T11:50:00.175264+00:00
Cases: 30 | Top-K: 5 | User: `rag-eval-sample-user`

## Summary

| Metric | Value |
| --- | ---: |
| Recall@K | 91.38% |
| Precision@K | 20.00% |
| MRR | 0.8879 |
| Citation precision | 20.00% |
| Citation recall | 91.38% |
| Negative refusal accuracy | 100.00% (1 evaluated) |
| Retrieval p50 | 3.75 ms |
| Retrieval p95 | 8.83 ms |
| Unsupported-claim rate | 0.00% |
| Invalid answer citations | 0 |

## Cases

| Case | Recall@K | Precision@K | MRR | First relevant rank | Retrieval latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| access-reset-expiry | 100.00% | 20.00% | 1.0000 | 1 | 7.32 ms |
| access-mfa | 100.00% | 20.00% | 1.0000 | 1 | 6.24 ms |
| access-session | 100.00% | 20.00% | 0.5000 | 2 | 4.10 ms |
| access-recovery | 100.00% | 25.00% | 1.0000 | 1 | 3.63 ms |
| retrieval-top-k | 100.00% | 20.00% | 1.0000 | 1 | 3.94 ms |
| retrieval-citation-format | 100.00% | 50.00% | 1.0000 | 1 | 3.75 ms |
| retrieval-isolation | 100.00% | 20.00% | 1.0000 | 1 | 4.62 ms |
| retrieval-fallback | 100.00% | 20.00% | 1.0000 | 1 | 3.19 ms |
| billing-invoice | 100.00% | 20.00% | 1.0000 | 1 | 3.23 ms |
| billing-refund | 0.00% | 0.00% | 0.0000 | - | 7.12 ms |
| billing-currency | 100.00% | 20.00% | 1.0000 | 1 | 4.92 ms |
| billing-trial | 100.00% | 20.00% | 1.0000 | 1 | 4.02 ms |
| operations-ingestion | 100.00% | 20.00% | 1.0000 | 1 | 3.92 ms |
| operations-incident | 100.00% | 20.00% | 1.0000 | 1 | 3.57 ms |
| operations-backup-and-invoice | 50.00% | 20.00% | 1.0000 | 1 | 4.13 ms |
| operations-status | 100.00% | 20.00% | 1.0000 | 1 | 3.54 ms |
| release-citations | 100.00% | 20.00% | 1.0000 | 1 | 4.91 ms |
| release-quotas | 100.00% | 20.00% | 1.0000 | 1 | 9.55 ms |
| release-rollback | 100.00% | 20.00% | 1.0000 | 1 | 3.90 ms |
| release-maintenance | 100.00% | 20.00% | 1.0000 | 1 | 3.65 ms |
| privacy-retention | 100.00% | 20.00% | 1.0000 | 1 | 3.43 ms |
| privacy-export | 100.00% | 20.00% | 1.0000 | 1 | 3.25 ms |
| privacy-sharing | 0.00% | 0.00% | 0.0000 | - | 3.20 ms |
| privacy-logs | 100.00% | 20.00% | 1.0000 | 1 | 3.64 ms |
| support-response | 100.00% | 20.00% | 1.0000 | 1 | 8.83 ms |
| support-escalation | 100.00% | 20.00% | 1.0000 | 1 | 3.48 ms |
| support-attachments | 100.00% | 25.00% | 1.0000 | 1 | 3.35 ms |
| support-language | 100.00% | 20.00% | 1.0000 | 1 | 3.48 ms |
| injection-ignore | 100.00% | 20.00% | 0.2500 | 4 | 3.35 ms |
| unanswerable-office | N/A | N/A | N/A | - | 3.30 ms |

## Interpretation

Citation correctness scores whether the RAG citations point to golden-relevant chunks. Hallucination detection is a lexical-support heuristic: it flags answer claims with low token overlap against retrieved chunk content and should be reviewed alongside model-based evaluation for production decisions.
