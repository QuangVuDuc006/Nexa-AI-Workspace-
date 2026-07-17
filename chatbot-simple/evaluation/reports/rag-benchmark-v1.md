# RAG Evaluation: rag-benchmark-v1

Generated: 2026-07-15T12:58:56.396541+00:00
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
| Retrieval p50 | 2.86 ms |
| Retrieval p95 | 3.66 ms |
| Unsupported-claim rate | 0.00% |
| Invalid answer citations | 0 |

## Cases

| Case | Recall@K | Precision@K | MRR | First relevant rank | Retrieval latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| access-reset-expiry | 100.00% | 20.00% | 1.0000 | 1 | 4.39 ms |
| access-mfa | 100.00% | 20.00% | 1.0000 | 1 | 3.28 ms |
| access-session | 100.00% | 20.00% | 0.5000 | 2 | 2.76 ms |
| access-recovery | 100.00% | 25.00% | 1.0000 | 1 | 2.78 ms |
| retrieval-top-k | 100.00% | 20.00% | 1.0000 | 1 | 2.83 ms |
| retrieval-citation-format | 100.00% | 50.00% | 1.0000 | 1 | 2.51 ms |
| retrieval-isolation | 100.00% | 20.00% | 1.0000 | 1 | 3.25 ms |
| retrieval-fallback | 100.00% | 20.00% | 1.0000 | 1 | 2.86 ms |
| billing-invoice | 100.00% | 20.00% | 1.0000 | 1 | 3.06 ms |
| billing-refund | 0.00% | 0.00% | 0.0000 | - | 3.23 ms |
| billing-currency | 100.00% | 20.00% | 1.0000 | 1 | 3.17 ms |
| billing-trial | 100.00% | 20.00% | 1.0000 | 1 | 2.80 ms |
| operations-ingestion | 100.00% | 20.00% | 1.0000 | 1 | 2.59 ms |
| operations-incident | 100.00% | 20.00% | 1.0000 | 1 | 2.78 ms |
| operations-backup-and-invoice | 50.00% | 20.00% | 1.0000 | 1 | 2.67 ms |
| operations-status | 100.00% | 20.00% | 1.0000 | 1 | 3.03 ms |
| release-citations | 100.00% | 20.00% | 1.0000 | 1 | 2.91 ms |
| release-quotas | 100.00% | 20.00% | 1.0000 | 1 | 2.61 ms |
| release-rollback | 100.00% | 20.00% | 1.0000 | 1 | 3.36 ms |
| release-maintenance | 100.00% | 20.00% | 1.0000 | 1 | 2.61 ms |
| privacy-retention | 100.00% | 20.00% | 1.0000 | 1 | 3.28 ms |
| privacy-export | 100.00% | 20.00% | 1.0000 | 1 | 2.85 ms |
| privacy-sharing | 0.00% | 0.00% | 0.0000 | - | 3.13 ms |
| privacy-logs | 100.00% | 20.00% | 1.0000 | 1 | 2.77 ms |
| support-response | 100.00% | 20.00% | 1.0000 | 1 | 2.69 ms |
| support-escalation | 100.00% | 20.00% | 1.0000 | 1 | 3.23 ms |
| support-attachments | 100.00% | 25.00% | 1.0000 | 1 | 2.73 ms |
| support-language | 100.00% | 20.00% | 1.0000 | 1 | 3.66 ms |
| injection-ignore | 100.00% | 20.00% | 0.2500 | 4 | 2.77 ms |
| unanswerable-office | N/A | N/A | N/A | - | 3.05 ms |

## Interpretation

Citation correctness scores whether the RAG citations point to golden-relevant chunks. Hallucination detection is a lexical-support heuristic: it flags answer claims with low token overlap against retrieved chunk content and should be reviewed alongside model-based evaluation for production decisions.
