# RAG Retrieval Operations

The default local embedding mode is deterministic and cost-free, but it is a development fallback rather than a semantic embedding model. Production deployments should configure a multilingual OpenAI-compatible embedding endpoint, then re-index every existing chunk.

```env
EMBEDDING_PROVIDER=openai-compatible
EMBEDDING_MODEL=<your-multilingual-embedding-model>
EMBEDDING_BASE_URL=https://your-provider.example/v1
EMBEDDING_API_KEY=<secret>
RAG_RETRIEVAL_MODE=hybrid
```

Hybrid retrieval fetches a bounded vector candidate set and reranks it with BM25 token evidence. `RAG_MIN_RELEVANCE_SCORE` removes weak global results; explicitly attached documents retain one representative chunk so multi-file summaries remain complete.

Re-index only after validating the provider and expected cost:

```powershell
cd chatbot-simple
python scripts/reindex_embeddings.py --user-id firebase-user-id
python scripts/reindex_embeddings.py --user-id firebase-user-id --apply
```

Run the RAG evaluation before and after a configuration change. Include real user-approved documents and Vietnamese paraphrases in addition to the synthetic fixture dataset.
