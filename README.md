<p align="center">
  Language: <a href="README.md">English</a> | <a href="README.vi.md">Tiếng Việt</a>
</p>

<p align="center">
  <img src="chatbot-dashboard/public/assets/Landing.png" alt="Nexa AI landing preview" width="760">
</p>

<h1 align="center">Nexa AI Workspace</h1>

<p align="center">
  A self-hosted, multi-user AI workspace with 17 provider definitions, encrypted BYOK credentials, hybrid document retrieval, source-linked citations, memory, streaming, and evaluation tooling.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10.11-blue">
  <img alt="Flask" src="https://img.shields.io/badge/Flask-3.0.3-black">
  <img alt="React" src="https://img.shields.io/badge/React-18.3-61DAFB">
  <img alt="Vite" src="https://img.shields.io/badge/Vite-6.0-646CFF">
  <img alt="Firebase Auth" src="https://img.shields.io/badge/Firebase-Auth-FFCA28">
  <img alt="Tests" src="https://img.shields.io/badge/tests-162%20passed-0A9EDC">
</p>

---

## Overview

I built Nexa to turn a clean chat interface into a configurable AI engineering workspace. Authenticated users can connect their own model providers, keep credentials encrypted at rest, upload private documents, retrieve user-scoped evidence, receive source-linked answers, and preserve personalization and conversation memory.

It is more than a tutorial “chat with PDF” application. The repository includes provider abstractions, production configuration validation, byte-level upload checks, resource quotas, pgvector and local retrieval paths, hybrid BM25 reranking, prompt-injection boundaries, citation post-processing, concurrent context preparation, deterministic RAG evaluation, latency benchmark scripts, database migrations, and regression tests.

The system has two web surfaces:

- A React/Vite landing application, served by Flask after it is built.
- A Flask/Jinja chat workspace with modular JavaScript for authentication, streaming, uploads, providers, Markdown/KaTeX, citations, and conversation management.

## Project Highlights

| Project highlight | Verified implementation |
| --- | --- |
| Provider abstraction | 17 provider definitions: 13 named cloud services, Ollama, LM Studio, OpenAI-compatible, and custom endpoints |
| Automated verification | **162 tests passed** on 2026-07-17 across auth, isolation, providers, memory, uploads, streaming, RAG, citations, evaluation, and frontend rendering behavior |
| RAG evaluation | A **34-case / 8-document synthetic golden dataset** with Recall@K, Precision@K, MRR, citation metrics, refusal checks, latency percentiles, and a lexical unsupported-claim heuristic |
| Retrieval | PostgreSQL/pgvector cosine search with HNSW or IVFFlat, plus a SQLite/legacy Python fallback and default hybrid BM25 reranking |
| Security boundaries | Firebase-verified sessions, CSRF and origin checks, encrypted BYOK keys, per-user ownership filters, byte-verified uploads, quotas, and untrusted-document prompt boundaries |
| Response path | Synchronous NDJSON token streaming with disconnect/error persistence and concurrent history, memory, and RAG preparation |
| Accepted uploads | Searchable PDF, DOCX, TXT, and Markdown documents; PNG, JPEG, WebP, and GIF image attachments |

## Why Nexa Is Different

| Basic RAG demo | Nexa |
| --- | --- |
| One hard-coded model provider | User-selectable saved connections across 17 provider definitions and custom OpenAI-compatible endpoints |
| API keys only in environment variables | Per-user BYOK connections encrypted with Fernet and masked in API responses |
| Single-user document search | Authenticated ownership checks across conversations, messages, providers, memories, documents, chunks, attachments, and citations |
| Extension-based upload acceptance | Server-side signature/content detection, filename sanitization, PDF action checks, DOCX archive validation, and processing limits |
| Similarity search only | Bounded vector candidates reranked with BM25 evidence and filtered by a configurable relevance floor |
| Retrieved text blended into the prompt | Explicit `BEGIN_UNTRUSTED_DOCUMENTS` boundaries, delimiter escaping, role-aware messages, and document prompt-injection instructions |
| Every retrieved source shown as a citation | Only valid model-emitted `[[cite:N]]` markers are retained; invalid/unknown markers are removed, adjacent duplicate clusters are collapsed, and the persisted source list is deduplicated |
| No quality harness | Dataset-driven retrieval, citation, refusal, heuristic faithfulness, and latency evaluation with JSON/Markdown reports |
| Serial prompt preparation | History, memory, and RAG are loaded concurrently with separate SQLAlchemy sessions in a bounded worker pool |

## Key Features

### Multi-Provider AI Routing

- Saved, per-user provider connections with encrypted API keys and model selection.
- Provider definitions for OpenAI, OpenRouter, Anthropic Claude, Google Gemini, Kimi/Moonshot, Groq, DeepSeek, Together AI, Mistral, Cohere, Fireworks AI, Perplexity, xAI Grok, Ollama, LM Studio, OpenAI-compatible, and custom endpoints.
- Dedicated Anthropic, Cohere, and Gemini adapters plus a shared OpenAI-compatible adapter.
- Model detection and connection testing where supported.
- Environment fallbacks for Gemini, OpenAI, and OpenRouter.

### Chat Workspace

- Authenticated conversations with create, rename, delete, clear, import, history, and feedback routes.
- Standard JSON chat and synchronous NDJSON streaming endpoints.
- Partial output is marked as stopped on client disconnect; provider failures are persisted as errors rather than completed messages.
- Markdown, KaTeX, accessible citation links, themes, mobile navigation, auto-scroll preferences, and incremental rendering for long conversations.
- Conversation summaries and bounded prompt-context fitting.

### Documents and Retrieval

- PDF, DOCX, TXT, and Markdown extraction with locally stored source files.
- Page-aware and heading-aware chunks; defaults are 1,500 characters with 250-character overlap.
- Chunk metadata includes document, page, inferred section, character range, and source excerpt.
- Deterministic 256-dimensional local hash embeddings for offline development and batched OpenAI-compatible semantic embeddings for configured environments.
- PostgreSQL/pgvector retrieval in production-oriented configurations; SQLite and `VECTOR_STORE=simple` use the Python cosine fallback.
- Hybrid vector candidate retrieval and in-process BM25 reranking by default.
- Attached-document balancing, multi-document summary sweeps, authenticated source downloads, and inline PDF previews.

### Citations, Memory, and Personalization

- Retrieved chunks receive request-scoped citation candidates with persistent document and chunk identities.
- The model is instructed to emit inline `[[cite:N]]` markers; the server validates markers and persists only retrieved sources that the final answer actually cites.
- Citation validation checks identity and formatting, not semantic entailment of every claim.
- Per-account personalization, manual memory CRUD, explicit memory phrase capture, heuristic automatic-memory hooks, sensitive-value rejection, and rolling conversation summaries.

## Screenshots

The repository already includes the following tracked visual assets; no generated demo media is required to inspect the interface.

| Default workspace | Interactive detail state |
| --- | --- |
| <img src="chatbot-dashboard\public\assets\Workspace.png" alt="Nexa AI normal interface state" width="420"> | <img src="chatbot-dashboard\public\assets\detail state.png" alt="Nexa AI hover and detail state" width="420"> |

## Architecture

```mermaid
flowchart TB
    Browser[Browser]
    Landing[React + Vite landing app]
    ChatUI[Jinja chat workspace + modular JS]
    Flask[Flask application]
    Auth[Firebase Admin verification<br/>Flask session + access policy]
    Routes[Auth, chat, provider, conversation,<br/>document, memory, upload, health routes]
    Context[Concurrent context pipeline<br/>history + memory + RAG]
    Providers[Native and OpenAI-compatible<br/>provider adapters]
    DB[(SQLAlchemy<br/>SQLite local / PostgreSQL production)]
    Vector[(pgvector or<br/>Python cosine fallback)]
    Files[(Local source-file storage)]
    Redis[(Redis rate-limit backend<br/>required in production mode)]

    Browser --> Flask
    Flask -->|serves built assets| Landing
    Flask --> ChatUI
    Flask --> Auth
    Flask --> Routes
    Routes --> Context
    Context --> Providers
    Routes --> DB
    Context --> Vector
    Routes --> Files
    Flask --> Redis
    Vector --> DB
```

Flask is the serving boundary: it serves the compiled React landing bundle when `chatbot-dashboard/dist/index.html` exists and falls back to a Jinja landing page otherwise. The authenticated chat workspace remains server-rendered rather than being a React SPA.

## RAG Pipeline

### Ingestion

```mermaid
flowchart LR
    Upload[Authenticated upload] --> Verify[Size + byte-signature/content checks]
    Verify --> Reserve[Atomic user quota reservation]
    Reserve --> Extract[PDF/DOCX/TXT/MD extraction]
    Extract --> Limits[Page, character, chunk, token,<br/>and processing-time limits]
    Limits --> Chunk[Normalize + page/heading-aware<br/>overlapping chunking]
    Chunk --> Embed[Local hash or batched<br/>OpenAI-compatible embeddings]
    Embed --> Store[Document + chunk metadata<br/>pgvector or JSON fallback]
    Store --> Source[Authenticated source file<br/>and citation metadata]
    Source --> Finalize[Finalize quota accounting]
```

For the current single-instance scope, document ingestion runs in the request process with quota reservations and bounded work.

### Query and response

```mermaid
flowchart LR
    Question[Question + authenticated user] --> Parallel{Prepare concurrently}
    Parallel --> History[Conversation history]
    Parallel --> Memory[Personalization + memory]
    Parallel --> Scope[User/document ownership scope]
    Scope --> Retrieve[Query embedding]
    Retrieve --> Candidates[pgvector candidates or<br/>Python cosine fallback]
    Candidates --> Hybrid[BM25 rerank + relevance floor]
    Hybrid --> Boundary[JSON chunks inside<br/>untrusted-document boundaries]
    History --> Prompt[Role-aware context assembly]
    Memory --> Prompt
    Boundary --> Prompt
    Prompt --> Provider[Selected provider stream]
    Provider --> Validate[Validate citation markers]
    Validate --> Persist[Persist answer, state, and<br/>actually cited sources]
```

Independent history, memory, and retrieval reads use a bounded thread pool. Each worker owns and closes its SQLAlchemy session. Non-streaming writeback remains on the route transaction; streaming completion, error, and disconnect handling use a separate persistence session inside the response generator. Automatic-memory analysis is scheduled after the initial chat transaction commits and is kept off the first-token path.

## Evaluation and Benchmarks

### Dataset-driven evaluation

I built the evaluation runner around the same user-scoped embedding and retrieval functions used by chat, so changes to chunking, embeddings, candidate selection, reranking, and citation metadata can be measured through one reproducible workflow. The current golden dataset contains **34 cases across eight synthetic documents and 32 chunks**, covering single- and multi-document retrieval, near duplicates, citation-focused queries, isolation policy, adversarial document instructions, Vietnamese paraphrases, and two unanswerable cases.

| Category | Implemented measurements |
| --- | --- |
| Retrieval quality | Recall@K, Precision@K, MRR, first relevant rank |
| Citation targets | Candidate citation precision/recall against labeled relevant chunks |
| Generated answers | Optional answer-citation precision/recall, missing/invalid citations, and negative-case refusal when answers are supplied |
| Faithfulness triage | Lexical unsupported-claim heuristic for flagging answers that need deeper review |
| Performance | Embedding, search, end-to-end retrieval, p50, and p95 latency |
| Reporting | Versioned JSON and Markdown reports; source excerpts excluded by default |

### Reproducible baseline

Verified on 2026-07-17 with deterministic 256-dimensional local hash embeddings, SQLite, `VECTOR_STORE=simple`, hybrid reranking, `top_k=5`, and no paid provider call. The latest run in this workspace produced:

| Cases | Recall@5 | Precision@5 | MRR | Citation target precision / recall | Negative refusal | Retrieval p50 / p95 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 34 | 85.94% | 18.91% | 0.8594 | 18.91% / 85.94% | 100% (2 cases) | 11.38 ms / 14.45 ms |

The current local evaluation provides a deterministic regression baseline over the included synthetic dataset. Because local hash embeddings are lexical, the next evaluation milestone is a semantic benchmark using production embedding models and realistic multilingual documents. The repository also includes a tracked [three-case sample report](chatbot-simple/evaluation/reports/current-sample-quality.md) that demonstrates the versioned JSON/Markdown report format.

### Reproduce the local evaluation

```powershell
cd chatbot-simple
$env:EMBEDDING_PROVIDER='local'
$env:EMBEDDING_MODEL='local-hash-embedding'
$env:EMBEDDING_DIMENSIONS='256'
$env:VECTOR_STORE='simple'
$evalDir = Join-Path $env:TEMP 'nexa-readme-evaluation'
python scripts/evaluate_rag.py `
  --dataset evaluation/datasets/rag_golden_sample.json `
  --seed `
  --database-url 'sqlite:///:memory:' `
  --output-dir $evalDir `
  --report-name verified-2026-07-17
```

Use `--answers-json answers.json` to evaluate externally generated answers. See [`docs/RAG_EVALUATION.md`](docs/RAG_EVALUATION.md) for the dataset schema and [`docs/RAG_RETRIEVAL.md`](docs/RAG_RETRIEVAL.md) for semantic-embedding and reindexing guidance.

### Benchmark tooling

Nexa includes reproducible benchmarks for retrieval backends and concurrent context preparation. Results are generated against deployment-specific data so they reflect the actual database, embedding configuration, document scale, and workload.

```powershell
cd chatbot-simple
$env:PYTHONPATH='.'
$env:EMBEDDING_PROVIDER='local'

# Legacy Python scan versus the configured retriever on existing owned data
python scripts/benchmark_retrieval.py `
  --user-id user-1 `
  --query 'retrieval policy' `
  --top-k 5 `
  --iterations 20

# Serial versus concurrent prompt preparation on an existing conversation
python scripts/benchmark_chat_context.py `
  --user-id user-1 `
  --conversation-id conv-1 `
  --query 'Summarize the uploaded policy' `
  --document-id doc-1 `
  --iterations 20
```

A pgvector comparison uses a migrated PostgreSQL database with representative owned chunks; the context benchmark uses existing user, conversation, and optional document fixtures. Keep embedding mode explicit when measuring a deployment so results remain reproducible and remote embedding usage is intentional.

## Security and Isolation

| Control | Implemented behavior |
| --- | --- |
| Authentication | Firebase ID tokens are verified server-side before Flask creates its own session |
| Access policy | Optional verified-email requirement plus allowed domains, individual emails, or intentional public sign-in |
| Request integrity | CSRF tokens and same-origin checks protect unsafe requests |
| BYOK credentials | Fernet encryption at rest, masked serialization, dedicated production credential secret |
| Tenant isolation | Authenticated `user_id` filters for conversations, messages, providers, memories, documents, chunks, attachments, source files, and citations |
| Upload admission | Server-generated storage names, byte-based type detection, UTF-8 validation, DOCX archive checks, PDF action/form checks, size limits, and quota reservations |
| RAG prompt boundary | Retrieved chunks are presented as lower-priority JSON data inside escaped untrusted-document delimiters, with explicit instructions not to change policy |
| Resource controls | Rate limits; file, image, document, conversation, provider, memory, storage, extraction, chunk, embedding-token, and ingestion-time bounds |
| Production validation | PostgreSQL, Redis rate limiting, non-default secrets, Firebase configuration, and an explicit auth policy are checked at startup |

These controls provide defense in depth. Deployment-specific Firebase, provider, Redis, and PostgreSQL/pgvector integrations should still be validated in the target environment.

## Tech Stack

### Backend and AI

| Technology | Purpose |
| --- | --- |
| Flask 3 / Gunicorn | WSGI application, APIs, server-rendered workspace, synchronous streaming |
| SQLAlchemy 2 / Alembic | Persistence, ownership queries, transactions, and migrations |
| PostgreSQL / pgvector | Production database and indexed vector similarity search |
| SQLite | Local development and deterministic test/evaluation database |
| HTTPX | Pooled asynchronous HTTP for non-streaming embedding requests |
| Firebase Admin SDK | Firebase token verification |
| Flask-Limiter / Redis | Request limiting; Redis is required by production mode |
| Cryptography / Fernet | Saved provider-key encryption |
| pypdf / python-docx | PDF and DOCX validation and extraction |
| pytest | Backend, security, RAG, and static chat frontend regression tests |

### Frontend

| Technology | Purpose |
| --- | --- |
| React 18 / Vite 6 | Landing application and build pipeline |
| Tailwind CSS | Landing styling |
| Framer Motion / Motion | Interaction and animation primitives |
| Three.js / React Three Fiber | Deferred landing-page visual effects |
| Firebase Web SDK | Browser authentication flow |
| Vanilla JavaScript modules | Server-rendered chat behavior |
| KaTeX | Math rendering in chat |

## Project Structure

```text
.
|-- chatbot-dashboard/                 # React/Vite landing application
|   |-- public/assets/                 # Tracked screenshots and visual assets
|   |-- src/components/                # Auth, layout, sections, and UI primitives
|   |-- src/data/landingData.js        # Landing content
|   |-- package.json
|   `-- vite.config.js                 # Build splitting and Flask dev proxy
|
|-- chatbot-simple/                    # Flask application
|   |-- app.py                         # App factory, blueprint registration, entry point
|   |-- routes/                        # Auth, chat, provider, conversation, document, memory, health
|   |-- services/                      # Config, security, persistence, AI, memory, uploads, RAG
|   |-- evaluation/                    # Dataset loader, metrics, runner, seed data, tracked sample report
|   |-- scripts/                       # Evaluation, retrieval/context benchmarks, embedding reindexing
|   |-- migrations/                    # Alembic migrations, including pgvector/citation storage
|   |-- static/ and templates/         # Server-rendered chat and fallback landing UI
|   |-- tests/                         # 16 pytest modules
|   |-- .env.example                   # Backend environment template
|   `-- requirements.txt
|
|-- docs/                              # RAG evaluation and retrieval operations guides
|-- CHANGELOG.md
|-- LICENSE
|-- README.vi.md
`-- README.md
```

## Setup and Local Development

### Prerequisites

- Python 3.10.11 or a compatible Python 3.10 environment.
- Node.js and npm for the React landing build and JavaScript-backed pytest cases.
- A Firebase project for real browser sign-in.
- At least one supported provider credential, unless using a local OpenAI-compatible runtime.
- PostgreSQL/pgvector and Redis only when validating production mode.

### 1. Clone the repository

```bash
git clone https://github.com/QuangVuDuc006/Nexa-AI-Workspace-.git
cd Nexa-AI-Workspace-
```

### 2. Configure the Flask application

```powershell
cd chatbot-simple
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

On macOS/Linux, activate with `source venv/bin/activate` and copy the template with `cp .env.example .env`.

Update `.env` with Firebase web/Admin settings and safe local secrets. The template sets `AUTH_ALLOW_PUBLIC_SIGNIN=false`, so local sign-in also requires `AUTH_ALLOWED_EMAILS`, `AUTH_ALLOWED_EMAIL_DOMAINS`, or an intentional development-only `AUTH_ALLOW_PUBLIC_SIGNIN=true`.

### 3. Configure and build the landing app

```powershell
cd ../chatbot-dashboard
npm ci
npm run build
```

Vite reads `VITE_FIREBASE_*` variables from its own environment, not from `chatbot-simple/.env`. Export matching variables before `npm run build`, or place them in an uncommitted `chatbot-dashboard/.env.local` file. The generated `dist/` directory is ignored, so every fresh clone or deployment must build it.

When `chatbot-dashboard/dist/index.html` exists, Flask serves the React landing app. Otherwise it serves `chatbot-simple/templates/landing.html`.

## Environment Variables

Start from [`chatbot-simple/.env.example`](chatbot-simple/.env.example). Key groups are summarized below; the template remains the authoritative list.

| Variable | Production requirement | Purpose |
| --- | --- | --- |
| `APP_ENV` | Set to `production` | Defaults to `development`; enables startup validation |
| `SECRET_KEY` | Required, non-default | Flask session secret |
| `DATABASE_URL` | PostgreSQL URL required | SQLite is supported for local development |
| `PROVIDER_CREDENTIAL_KEY` | Required | Dedicated stable key material for encrypted provider credentials |
| `VITE_FIREBASE_*` | Required | Firebase browser configuration; also expose to the Vite build environment |
| `FIREBASE_CREDENTIALS_JSON`, `FIREBASE_CREDENTIALS`, or `GOOGLE_APPLICATION_CREDENTIALS` | One required | Firebase Admin credentials |
| `AUTH_ALLOW_PUBLIC_SIGNIN` / `AUTH_ALLOWED_EMAIL_DOMAINS` / `AUTH_ALLOWED_EMAILS` | Explicit policy required | Controls which verified Firebase users may create a session |
| `RATE_LIMIT_BACKEND` / `REDIS_URL` | `redis` and URL required | Shared production rate-limit state |
| `UPLOAD_STORAGE_DIR` | Configure persistent path | Local document/image source storage |
| `MAX_UPLOAD_MB` / `MAX_UPLOAD_STORAGE_MB_PER_USER` | Optional bounds | File and per-user storage limits |
| `CHAT_CONTEXT_WORKERS` / `CHAT_BACKGROUND_WORKERS` | Tune with DB/WSGI capacity | Bounded context and automatic-memory pools |
| `RAG_ENABLED` / `RAG_TOP_K` | Optional | Retrieval switch and result count |
| `VECTOR_STORE` | Normally `pgvector` | Use `simple` for the legacy Python scan |
| `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` | Configure semantic provider as needed | `local` hash embeddings are the offline default; `openai` and `openai-compatible` are supported |
| `EMBEDDING_DIMENSIONS` | Must match schema and provider | Default `256`; dimension changes require migration/reindexing |
| `EMBEDDING_API_KEY` / `EMBEDDING_BASE_URL` | Required for remote embeddings | OpenAI-compatible embeddings endpoint |
| `RAG_RETRIEVAL_MODE` / `RAG_CANDIDATE_K` | Optional | Default `hybrid`; controls bounded candidates |
| `RAG_HYBRID_SEMANTIC_WEIGHT` / `RAG_MIN_RELEVANCE_SCORE` | Optional | Hybrid weighting and relevance filtering |
| `RAG_MAX_*` / `RAG_INGESTION_TIMEOUT_SECONDS` | Recommended | Page, character, chunk, token, and processing-time bounds |
| `PGVECTOR_INDEX_TYPE` / index tuning variables | Optional | HNSW default or IVFFlat index configuration |

Changing `PROVIDER_CREDENTIAL_KEY` without a rotation procedure makes existing saved provider keys undecryptable. Changing embedding model or dimensions requires reindexing existing chunks.

## Run Locally

### Flask backend and chat workspace

```powershell
cd chatbot-simple
.\venv\Scripts\Activate.ps1
python app.py
```

Open `http://127.0.0.1:5000`.

| Route | Purpose |
| --- | --- |
| `/` | Built React landing page or Jinja fallback |
| `/login` / `/register` | Firebase authentication pages |
| `/chat` | Authenticated chat workspace |
| `/health` | Liveness response and environment name |
| `/ready` | Database readiness via `SELECT 1` |

### Vite development server

The Vite proxy defaults to Flask on port `5001`, while `python app.py` defaults to `5000`. Point the proxy at the running backend:

```powershell
cd chatbot-dashboard
$env:VITE_FLASK_PROXY_TARGET='http://127.0.0.1:5000'
npm run dev
```

On macOS/Linux, use `VITE_FLASK_PROXY_TARGET=http://127.0.0.1:5000 npm run dev`.

### Database migrations

```powershell
cd chatbot-simple
alembic upgrade head
```

For PostgreSQL, enable the `vector` extension and set the final embedding dimensions before running the pgvector migration:

```powershell
$env:DATABASE_URL='postgresql+psycopg2://user:password@localhost:5432/nexa'
$env:EMBEDDING_DIMENSIONS='256'
$env:PGVECTOR_INDEX_TYPE='hnsw'
alembic upgrade head
```

Use the actual remote provider dimension instead of `256` when configuring semantic embeddings. Reindex existing chunks with `python scripts/reindex_embeddings.py --user-id <firebase-user-id> --apply` after an approved model/dimension change; see [`docs/RAG_RETRIEVAL.md`](docs/RAG_RETRIEVAL.md).

## Testing

Verified on 2026-07-17 with Python 3.10.11 and pytest 8.3.4: **162 tests passed** across authentication, tenant isolation, provider routing, memory, uploads, streaming persistence, RAG, citations, evaluation, and frontend rendering behavior.

```powershell
cd chatbot-simple
$env:PYTHONPATH='.'
python -m pytest -q -p no:cacheprovider
```

Latest result: **162 passed with 116 warnings**. The warnings are concentrated in expected local credential fallback paths and scoped-session reconfiguration exercised by tests.

Coverage areas include:

- Firebase token/session policy, CSRF, origin and rate-limit behavior.
- Cross-user isolation for conversations, providers, memories, documents, chunks, attachments, and RAG.
- Provider payloads, model normalization, key encryption, and mocked provider routing.
- Upload content validation, hostile filenames, PDF safety, quotas, and source-file ownership.
- Streaming persistence, disconnect/error behavior, conversation summaries, and context assembly.
- RAG chunking, hybrid retrieval, multi-document behavior, prompt boundaries, citations, and evaluation reports.
- Static chat Markdown/citation rendering through Node-backed pytest cases.

The React landing production build was also verified on 2026-07-17:

```powershell
cd chatbot-dashboard
npm run build -- --outDir "$env:TEMP\nexa-readme-build" --emptyOutDir
```

Result: **build succeeded after transforming 2,048 modules**. Vite reported one chunk-size warning for the minified `three-vendor` bundle.

External providers and Firebase are mocked in the automated suite; live infrastructure validation is handled in the target deployment environment. React unit/E2E coverage and CI quality gates are planned next steps.

## Deployment

Nexa can be deployed as a Flask/Gunicorn application backed by PostgreSQL, pgvector, Redis, Firebase, and persistent source-file storage. After building the React landing app and applying the database migrations, run the WSGI application with:

```bash
cd chatbot-simple
gunicorn app:app
```

Production mode validates the following at startup:

- A PostgreSQL `DATABASE_URL`.
- Redis-backed rate limiting with `RATE_LIMIT_BACKEND=redis` and `REDIS_URL`.
- Non-default `SECRET_KEY` and a dedicated `PROVIDER_CREDENTIAL_KEY`.
- Firebase browser configuration and Firebase Admin credentials.
- An explicit public-sign-in or email allowlist policy.

Use `/health` for liveness and `/ready` for database readiness. Operators are responsible for applying Alembic migrations, enabling the PostgreSQL `vector` extension, supplying durable storage at `UPLOAD_STORAGE_DIR`, and validating live Firebase/provider integrations. The current React assets and Flask routes use same-origin paths; a split frontend deployment needs corresponding reverse-proxy routing.

The current deployment model is optimized for a self-hosted single instance with a persistent mounted volume. Docker packaging, CI automation, shared object storage, multi-instance deployment guidance, and a public deployment example are planned milestones.

## Engineering Decisions

Nexa was designed around practical trade-offs: keeping local development accessible, maintaining explicit control over the RAG pipeline, and providing a clear path toward production infrastructure.

| Decision | Why I chose it | Trade-off |
| --- | --- | --- |
| Flask/WSGI with synchronous provider iterators | Preserve the NDJSON streaming and provider-adapter contract | Long streams occupy WSGI workers, so worker capacity must match the expected concurrency |
| Concurrent independent context reads | Overlap history, memory, and RAG preparation to reduce first-token delay without changing prompt order | Worker count must be sized with SQLAlchemy and Gunicorn capacity |
| Separate SQLAlchemy session per context worker | Keep non-thread-safe session state isolated | Each chat request can use more concurrent reads and database connections |
| PostgreSQL + pgvector | Keep relational ownership data and vector retrieval in one persistence layer | Embedding dimensions and vector indexes require deliberate migration and reindexing |
| Local hash embeddings by default | Provide deterministic, offline, cost-free development and evaluation | Lexical behavior is a baseline; semantic deployments need remote embeddings |
| OpenAI-compatible remote embeddings | Support configurable semantic providers with batching and pooled HTTP | Document text is sent to the configured provider and needs credential, privacy, and cost governance |
| Hybrid BM25 reranking over bounded candidates | Add lexical evidence without another managed service | BM25 only reranks the retrieved candidate set |
| React landing + server-rendered chat | Pair a polished public surface with the established Flask workspace | Two frontend stacks have separate build and environment concerns |
| Local source-file storage | Keep local and single-instance deployment straightforward | Horizontal scaling requires shared object storage |

## Current Scope

Nexa currently targets self-hosted, multi-user workspaces and single-instance deployments. Its production-oriented configuration combines Flask/Gunicorn, PostgreSQL/pgvector, Redis, Firebase, and persistent file storage while keeping SQLite and deterministic embeddings available for local development.

The main boundaries of the current release are:

- Source documents are stored on the local filesystem rather than shared object storage.
- Document ingestion and background memory/summary hooks run in the application process rather than a durable worker queue.
- The published baseline is a deterministic local evaluation; a realistic semantic benchmark is the next evaluation milestone.
- Each account has an isolated personal workspace; organization-level workspaces and shared administration are not part of the current release.

## Roadmap

- Publish a versioned semantic RAG benchmark over realistic multilingual documents with generated-answer and citation review.
- Measure pgvector retrieval and concurrent context preparation at representative scale, including p50/p95 latency and request-cost metadata.
- Move document ingestion to a durable background queue and add shared object storage for multi-instance deployments.
- Add React unit and E2E coverage, then enforce backend tests and frontend builds through CI quality gates.
- Publish Docker and platform deployment examples.
- Add OCR for scanned documents and evaluate a learned reranker against the golden dataset.
- Add provider-key rotation and deployment-specific secret-management guidance.
- Publish a hosted demo and concise interaction GIF.

## Credits

Built by **Vu Duc Quang** as an AI engineering and full-stack workspace project.

Nexa is released under the [MIT License](LICENSE) and uses open-source tools across Flask, React, Firebase, SQLAlchemy, Alembic, pgvector, HTTPX, KaTeX, and Vite.