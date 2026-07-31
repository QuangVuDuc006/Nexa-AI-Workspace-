<p align="center">
  Ngôn ngữ: <a href="README.md">English</a> | <a href="README.vi.md">Tiếng Việt</a>
</p>

<p align="center">
  <img src="chatbot-dashboard/public/assets/Landing.png" alt="Ảnh xem trước landing page Nexa AI" width="760">
</p>

<h1 align="center">Nexa AI Workspace</h1>

<p align="center">
  Không gian làm việc AI tự host, đa người dùng với 17 định nghĩa provider, BYOK được mã hóa, retrieval tài liệu hybrid, citation có liên kết nguồn, memory, streaming và bộ công cụ đánh giá.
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

## Tổng quan

Tôi xây dựng Nexa để biến một giao diện chat gọn gàng thành không gian làm việc AI có thể cấu hình. Người dùng đã xác thực có thể kết nối provider mô hình của riêng mình, lưu credential được mã hóa khi lưu trữ, tải tài liệu riêng tư lên, truy xuất bằng chứng theo phạm vi người dùng, nhận câu trả lời có liên kết nguồn và duy trì cá nhân hóa cùng memory hội thoại.

Đây không chỉ là ứng dụng “chat với PDF” theo hướng dẫn cơ bản. Repository có abstraction cho provider, kiểm tra cấu hình production, kiểm tra upload ở mức byte, quota tài nguyên, đường retrieval pgvector và local, rerank BM25 hybrid, ranh giới chống prompt injection, hậu xử lý citation, chuẩn bị context đồng thời, đánh giá RAG xác định, script benchmark độ trễ, database migration và regression test.

Hệ thống có hai bề mặt web:

- Landing application React/Vite, được Flask phục vụ sau khi build.
- Workspace chat Flask/Jinja với JavaScript module hóa cho xác thực, streaming, upload, provider, Markdown/KaTeX, citation và quản lý hội thoại.

## Điểm nổi bật của dự án

| Điểm nổi bật của dự án | Phần đã triển khai và xác minh |
| --- | --- |
| Abstraction provider | 17 định nghĩa provider: 13 dịch vụ cloud có tên, Ollama, LM Studio, OpenAI-compatible và endpoint custom |
| Kiểm thử tự động | **162 test đã pass** vào ngày 2026-07-17, bao phủ auth, isolation, provider, memory, upload, streaming, RAG, citation, evaluation và hành vi render frontend |
| Đánh giá RAG | Bộ dữ liệu golden tổng hợp **34 ca / 8 tài liệu** với Recall@K, Precision@K, MRR, metric citation, kiểm tra từ chối, percentile độ trễ và heuristic claim không được hỗ trợ |
| Retrieval | Tìm kiếm cosine PostgreSQL/pgvector với HNSW hoặc IVFFlat, kèm fallback SQLite/Python cũ và rerank BM25 hybrid mặc định |
| Ranh giới bảo mật | Session được Firebase xác thực, kiểm tra CSRF và origin, BYOK được mã hóa, bộ lọc ownership theo user, upload được kiểm tra byte, quota và ranh giới prompt cho tài liệu không tin cậy |
| Đường phản hồi | Streaming token NDJSON đồng bộ, lưu trạng thái khi ngắt kết nối/lỗi, và chuẩn bị history, memory, RAG đồng thời |
| Upload chấp nhận | Tài liệu có thể tìm kiếm PDF, DOCX, TXT, Markdown; ảnh đính kèm PNG, JPEG, WebP và GIF |

## Điều gì làm Nexa khác biệt

| Demo RAG cơ bản | Nexa |
| --- | --- |
| Một provider mô hình được hard-code | Kết nối đã lưu do người dùng chọn, trải trên 17 định nghĩa provider và endpoint OpenAI-compatible custom |
| API key chỉ đặt trong biến môi trường | Kết nối BYOK theo từng user được mã hóa bằng Fernet và được mask trong phản hồi API |
| Tìm kiếm tài liệu một người dùng | Kiểm tra ownership cho conversations, messages, providers, memories, documents, chunks, attachments và citations |
| Chỉ chấp nhận upload theo extension | Phát hiện signature/nội dung ở server, sanitize filename, kiểm tra hành động PDF, validate archive DOCX và giới hạn xử lý |
| Chỉ similarity search | Vector candidate có giới hạn được rerank bằng bằng chứng BM25 và lọc theo ngưỡng relevance cấu hình được |
| Văn bản retrieval trộn trực tiếp vào prompt | Ranh giới `BEGIN_UNTRUSTED_DOCUMENTS` rõ ràng, escape delimiter, role-aware messages và chỉ dẫn chống prompt injection từ tài liệu |
| Hiển thị citation cho mọi nguồn retrieval | Chỉ giữ marker `[[cite:N]]` hợp lệ do model phát ra; marker không hợp lệ/không rõ bị loại, cụm trùng liền kề được gộp và danh sách nguồn lưu lại được khử trùng lặp |
| Không có quality harness | Đánh giá retrieval, citation, từ chối, faithfulness heuristic và độ trễ theo dataset, xuất report JSON/Markdown |
| Chuẩn bị prompt tuần tự | History, memory và RAG được tải đồng thời với SQLAlchemy session riêng trong worker pool có giới hạn |

## Tính năng chính

### Điều phối nhiều AI provider

- Kết nối provider lưu theo từng user với API key mã hóa và lựa chọn model.
- Định nghĩa provider cho OpenAI, OpenRouter, Anthropic Claude, Google Gemini, Kimi/Moonshot, Groq, DeepSeek, Together AI, Mistral, Cohere, Fireworks AI, Perplexity, xAI Grok, Ollama, LM Studio, OpenAI-compatible và endpoint custom.
- Adapter riêng cho Anthropic, Cohere và Gemini; adapter OpenAI-compatible dùng chung.
- Detect model và test connection khi provider hỗ trợ.
- Fallback theo environment cho Gemini, OpenAI và OpenRouter.

### Workspace chat

- Hội thoại cần xác thực với route tạo, đổi tên, xóa, xóa lịch sử, import, xem history và feedback.
- Endpoint chat JSON tiêu chuẩn và streaming NDJSON đồng bộ.
- Output một phần được đánh dấu đã dừng khi client ngắt kết nối; lỗi provider được lưu là lỗi thay vì tin nhắn hoàn tất.
- Markdown, KaTeX, liên kết citation có thể truy cập, theme, điều hướng mobile, tùy chọn auto-scroll và render gia tăng cho hội thoại dài.
- Conversation summary và điều chỉnh context prompt có giới hạn.

### Tài liệu và retrieval

- Trích xuất PDF, DOCX, TXT và Markdown với file nguồn lưu cục bộ.
- Chunk có thông tin trang và heading; mặc định 1.500 ký tự với overlap 250 ký tự.
- Metadata chunk gồm document, trang, section suy luận, khoảng ký tự và source excerpt.
- Local hash embedding 256 chiều xác định cho development offline; OpenAI-compatible semantic embedding theo batch cho môi trường đã cấu hình.
- Retrieval PostgreSQL/pgvector trong cấu hình hướng production; SQLite và `VECTOR_STORE=simple` dùng Python cosine fallback.
- Vector candidate retrieval và BM25 rerank in-process hybrid mặc định.
- Cân bằng tài liệu đính kèm, quét tóm tắt nhiều tài liệu, tải file nguồn đã xác thực và xem trước PDF inline.

### Citation, memory và cá nhân hóa

- Chunk retrieval nhận citation candidate theo request, với identity document/chunk bền vững.
- Model được hướng dẫn phát marker `[[cite:N]]` inline; server kiểm tra marker và chỉ lưu nguồn retrieval mà câu trả lời cuối thực sự trích dẫn.
- Citation validation kiểm tra identity và format, không kiểm chứng semantic entailment của từng claim.
- Personalization theo tài khoản, CRUD memory thủ công, bắt cụm explicit memory, automatic-memory heuristic, loại bỏ giá trị nhạy cảm và conversation summary cuộn.

## Ảnh chụp màn hình

Repository đã có các visual asset được track sau; không cần demo media được tạo mới để kiểm tra giao diện.

| Workspace mặc định | Trạng thái tương tác chi tiết |
| --- | --- |
| <img src="chatbot-dashboard\public\assets\Workspace.png" alt="Trạng thái giao diện Nexa AI bình thường" width="420"> | <img src="chatbot-dashboard\public\assets\detail state.png" alt="Trạng thái hover và chi tiết của Nexa AI" width="420"> |

## Kiến trúc

```mermaid
flowchart TB
    Browser[Trình duyệt]
    Landing[Landing app React + Vite]
    ChatUI[Workspace chat Jinja + JS module]
    Flask[Ứng dụng Flask]
    Auth[Xác thực Firebase Admin<br/>Flask session + access policy]
    Routes[Route auth, chat, provider, hội thoại,<br/>tài liệu, memory, upload, health]
    Context[Pipeline context đồng thời<br/>history + memory + RAG]
    Providers[Adapter native và OpenAI-compatible<br/>cho provider]
    DB[(SQLAlchemy<br/>SQLite local / PostgreSQL production)]
    Vector[(pgvector hoặc<br/>Python cosine fallback)]
    Files[(Lưu file nguồn cục bộ)]
    Redis[(Backend rate-limit Redis<br/>bắt buộc trong production)]

    Browser --> Flask
    Flask -->|phục vụ asset đã build| Landing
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

Flask là ranh giới phục vụ: khi `chatbot-dashboard/dist/index.html` tồn tại, Flask phục vụ bundle React đã biên dịch; nếu không, nó fallback về landing page Jinja. Workspace chat đã xác thực vẫn là server-rendered, không phải React SPA.

## Pipeline RAG

### Ingestion

```mermaid
flowchart LR
    Upload[Upload đã xác thực] --> Verify[Kiểm tra kích thước + signature/nội dung byte]
    Verify --> Reserve[Reservation quota theo user có tính nguyên tử]
    Reserve --> Extract[Trích xuất PDF/DOCX/TXT/MD]
    Extract --> Limits[Giới hạn trang, ký tự, chunk, token<br/>và thời gian xử lý]
    Limits --> Chunk[Normalize + chunk overlap<br/>theo trang/heading]
    Chunk --> Embed[Local hash hoặc embedding<br/>OpenAI-compatible theo batch]
    Embed --> Store[Metadata document + chunk<br/>pgvector hoặc JSON fallback]
    Store --> Source[File nguồn đã xác thực<br/>và metadata citation]
    Source --> Finalize[Hoàn tất hạch toán quota]
```

Trong phạm vi single-instance hiện tại, ingestion tài liệu chạy trong process xử lý request với quota reservation và giới hạn công việc.

### Truy vấn và phản hồi

```mermaid
flowchart LR
    Question[Câu hỏi + user đã xác thực] --> Parallel{Chuẩn bị đồng thời}
    Parallel --> History[Lịch sử hội thoại]
    Parallel --> Memory[Personalization + memory]
    Parallel --> Scope[Phạm vi ownership user/document]
    Scope --> Retrieve[Query embedding]
    Retrieve --> Candidates[pgvector candidate hoặc<br/>Python cosine fallback]
    Candidates --> Hybrid[BM25 rerank + relevance floor]
    Hybrid --> Boundary[JSON chunk trong ranh giới<br/>tài liệu không tin cậy]
    History --> Prompt[Ghép context role-aware]
    Memory --> Prompt
    Boundary --> Prompt
    Prompt --> Provider[Streaming từ provider đã chọn]
    Provider --> Validate[Kiểm tra marker citation]
    Validate --> Persist[Lưu câu trả lời, trạng thái<br/>và nguồn thực sự được trích dẫn]
```

Các lượt đọc history, memory và retrieval độc lập dùng thread pool có giới hạn. Mỗi worker sở hữu và đóng SQLAlchemy session riêng. Ghi dữ liệu non-streaming vẫn ở route transaction; khi streaming hoàn tất, lỗi hoặc ngắt kết nối, hệ thống dùng persistence session riêng bên trong response generator. Automatic-memory được schedule sau khi chat transaction ban đầu commit và không nằm trên đường first-token.

## Đánh giá và benchmark

### Đánh giá dựa trên dataset

Tôi xây dựng evaluation runner dựa trên cùng các hàm embedding và retrieval theo phạm vi user mà chat sử dụng. Vì vậy, thay đổi về chunking, embedding, chọn candidate, reranking và metadata citation đều có thể được đo bằng một quy trình tái lập. Golden dataset hiện có **34 ca trên tám tài liệu tổng hợp và 32 chunk**, bao phủ retrieval một/nhiều tài liệu, near duplicate, truy vấn tập trung vào citation, policy isolation, chỉ dẫn tài liệu đối nghịch, paraphrase tiếng Việt và hai ca không thể trả lời.

| Hạng mục | Chỉ số đã triển khai |
| --- | --- |
| Chất lượng retrieval | Recall@K, Precision@K, MRR, thứ hạng relevant đầu tiên |
| Citation target | Precision/recall citation candidate so với chunk relevant đã gán nhãn |
| Câu trả lời sinh ra | Answer-citation precision/recall tùy chọn, citation thiếu/không hợp lệ và từ chối ca negative khi có câu trả lời đầu vào |
| Faithfulness triage | Heuristic lexical cho unsupported claim, giúp đánh dấu các câu trả lời cần được xem xét sâu hơn |
| Hiệu năng | Embedding, search, retrieval end-to-end, độ trễ p50 và p95 |
| Report | Report JSON và Markdown có version; source excerpt bị loại mặc định |

### Baseline có thể tái lập

Đã xác minh ngày 2026-07-17 với local hash embedding xác định 256 chiều, SQLite, `VECTOR_STORE=simple`, hybrid reranking, `top_k=5` và không gọi provider trả phí. Lần chạy mới nhất trong workspace này cho kết quả:

| Số ca | Recall@5 | Precision@5 | MRR | Citation target precision / recall | Từ chối negative | Retrieval p50 / p95 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 34 | 85.94% | 18.91% | 0.8594 | 18.91% / 85.94% | 100% (2 ca) | 11.38 ms / 14.45 ms |

Evaluation local hiện tại tạo baseline regression xác định trên dataset tổng hợp đi kèm. Do local hash embedding có tính lexical, cột mốc đánh giá tiếp theo là benchmark semantic sử dụng embedding production và tài liệu đa ngôn ngữ thực tế. Repository cũng có [sample report ba ca](chatbot-simple/evaluation/reports/current-sample-quality.md) đã được track, minh họa định dạng report JSON/Markdown có version.

### Chạy lại evaluation local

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

Dùng `--answers-json answers.json` để đánh giá câu trả lời do hệ thống bên ngoài sinh. Xem [`docs/RAG_EVALUATION.md`](docs/RAG_EVALUATION.md) để biết schema dataset và [`docs/RAG_RETRIEVAL.md`](docs/RAG_RETRIEVAL.md) để biết hướng dẫn semantic embedding và reindex.

### Công cụ benchmark

Nexa có benchmark tái lập cho backend retrieval và việc chuẩn bị context đồng thời. Kết quả được tạo trên dữ liệu theo từng deployment để phản ánh database, cấu hình embedding, quy mô tài liệu và workload thực tế.

```powershell
cd chatbot-simple
$env:PYTHONPATH='.'
$env:EMBEDDING_PROVIDER='local'

# Python scan cũ so với retriever đã cấu hình trên dữ liệu sở hữu sẵn có
python scripts/benchmark_retrieval.py `
  --user-id user-1 `
  --query 'retrieval policy' `
  --top-k 5 `
  --iterations 20

# Chuẩn bị prompt tuần tự so với đồng thời trên một hội thoại có sẵn
python scripts/benchmark_chat_context.py `
  --user-id user-1 `
  --conversation-id conv-1 `
  --query 'Summarize the uploaded policy' `
  --document-id doc-1 `
  --iterations 20
```

So sánh pgvector sử dụng PostgreSQL đã migrate với các chunk đại diện thuộc user; context benchmark sử dụng user, conversation và document tùy chọn đã tồn tại. Hãy đặt rõ embedding mode khi đo một deployment để kết quả có thể tái lập và việc dùng remote embedding là chủ động.

## Bảo mật và cô lập người dùng

| Kiểm soát | Hành vi đã triển khai |
| --- | --- |
| Xác thực | Firebase ID token được verify ở server trước khi Flask tạo session riêng |
| Access policy | Có thể yêu cầu email verified, allow domain, email riêng lẻ hoặc chủ động mở public sign-in |
| Tính toàn vẹn request | CSRF token và kiểm tra same-origin bảo vệ unsafe request |
| BYOK credential | Mã hóa Fernet khi lưu, serialization được mask, secret production riêng |
| Tenant isolation | Bộ lọc `user_id` đã xác thực cho conversations, messages, providers, memories, documents, chunks, attachments, source files và citations |
| Tiếp nhận upload | Tên lưu do server tạo, phát hiện type theo byte, validate UTF-8, kiểm tra archive DOCX, PDF action/form, giới hạn kích thước và quota reservation |
| Ranh giới prompt RAG | Chunk retrieval được trình bày là JSON cấp thấp hơn trong delimiter tài liệu không tin cậy đã escape, với chỉ dẫn rõ không được thay đổi policy |
| Kiểm soát tài nguyên | Rate limit; giới hạn file, ảnh, document, conversation, provider, memory, storage, extraction, chunk, embedding-token và thời gian ingestion |
| Kiểm tra production | PostgreSQL, Redis rate limiting, secret không mặc định, cấu hình Firebase và auth policy rõ ràng được kiểm tra khi startup |

Các kiểm soát này tạo thành nhiều lớp phòng vệ. Firebase, provider, Redis và PostgreSQL/pgvector trong môi trường triển khai thực tế vẫn nên được xác thực theo từng deployment.

## Tech Stack

### Backend và AI

| Công nghệ | Mục đích |
| --- | --- |
| Flask 3 / Gunicorn | Ứng dụng WSGI, API, workspace server-rendered, streaming đồng bộ |
| SQLAlchemy 2 / Alembic | Persistence, ownership query, transaction và migration |
| PostgreSQL / pgvector | Database production và vector similarity search có index |
| SQLite | Database local development và test/evaluation xác định |
| HTTPX | HTTP async pooled cho embedding request không streaming |
| Firebase Admin SDK | Verify Firebase token |
| Flask-Limiter / Redis | Rate limit request; Redis bắt buộc ở production mode |
| Cryptography / Fernet | Mã hóa provider key đã lưu |
| pypdf / python-docx | Validate và trích xuất PDF/DOCX |
| pytest | Regression test backend, security, RAG và static chat frontend |

### Frontend

| Công nghệ | Mục đích |
| --- | --- |
| React 18 / Vite 6 | Landing application và build pipeline |
| Tailwind CSS | Styling landing |
| Framer Motion / Motion | Primitive animation và tương tác |
| Three.js / React Three Fiber | Hiệu ứng trực quan landing được tải trì hoãn |
| Firebase Web SDK | Luồng xác thực browser |
| Vanilla JavaScript modules | Hành vi chat server-rendered |
| KaTeX | Render công thức toán trong chat |

## Cấu trúc project

```text
.
|-- chatbot-dashboard/                 # Landing application React/Vite
|   |-- public/assets/                 # Screenshot và visual asset đã track
|   |-- src/components/                # Auth, layout, section và UI primitive
|   |-- src/data/landingData.js        # Nội dung landing
|   |-- package.json
|   `-- vite.config.js                 # Chia build bundle và Flask dev proxy
|
|-- chatbot-simple/                    # Ứng dụng Flask
|   |-- app.py                         # App factory, đăng ký blueprint, entry point
|   |-- routes/                        # Auth, chat, provider, conversation, document, memory, health
|   |-- services/                      # Config, security, persistence, AI, memory, uploads, RAG
|   |-- evaluation/                    # Dataset loader, metrics, runner, seed data, sample report đã track
|   |-- scripts/                       # Evaluation, benchmark retrieval/context, reindex embedding
|   |-- migrations/                    # Alembic migration, gồm pgvector/citation storage
|   |-- static/ and templates/         # Chat server-rendered và fallback landing UI
|   |-- tests/                         # 16 pytest module
|   |-- .env.example                   # Template environment backend
|   `-- requirements.txt
|
|-- docs/                              # Hướng dẫn RAG evaluation và retrieval operations
|-- CHANGELOG.md
|-- LICENSE
|-- README.vi.md
`-- README.md
```

## Cài đặt và phát triển local

### Điều kiện cần

- Python 3.10.11 hoặc môi trường Python 3.10 tương thích.
- Node.js và npm để build landing React và chạy các pytest case dựa trên JavaScript.
- Firebase project nếu cần đăng nhập browser thật.
- Credential của ít nhất một provider được hỗ trợ, trừ khi dùng runtime OpenAI-compatible local.
- PostgreSQL/pgvector và Redis chỉ khi kiểm tra production mode.

### 1. Clone repository

```bash
git clone https://github.com/QuangVuDuc006/Nexa-AI-Workspace-.git
cd Nexa-AI-Workspace-
```

### 2. Cấu hình ứng dụng Flask

```powershell
cd chatbot-simple
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Trên macOS/Linux, activate bằng `source venv/bin/activate` và copy template bằng `cp .env.example .env`.

Cập nhật `.env` bằng Firebase web/Admin settings và secret local an toàn. Template đặt `AUTH_ALLOW_PUBLIC_SIGNIN=false`, vì vậy đăng nhập local cũng cần `AUTH_ALLOWED_EMAILS`, `AUTH_ALLOWED_EMAIL_DOMAINS` hoặc chủ động đặt `AUTH_ALLOW_PUBLIC_SIGNIN=true` chỉ cho development.

### 3. Cấu hình và build landing app

```powershell
cd ../chatbot-dashboard
npm ci
npm run build
```

Vite đọc biến `VITE_FIREBASE_*` từ environment riêng, không tự đọc `chatbot-simple/.env`. Hãy export các biến tương ứng trước `npm run build`, hoặc đặt chúng vào file chưa commit `chatbot-dashboard/.env.local`. Thư mục `dist/` sinh ra bị ignore, nên mọi fresh clone hoặc deployment đều phải build.

Khi `chatbot-dashboard/dist/index.html` tồn tại, Flask phục vụ landing app React. Nếu không, Flask phục vụ `chatbot-simple/templates/landing.html`.

## Biến môi trường

Bắt đầu từ [`chatbot-simple/.env.example`](chatbot-simple/.env.example). Các nhóm quan trọng được tóm tắt dưới đây; template vẫn là danh sách đầy đủ có thẩm quyền.

| Biến | Yêu cầu trong production | Mục đích |
| --- | --- | --- |
| `APP_ENV` | Đặt là `production` | Mặc định là `development`; bật kiểm tra startup |
| `SECRET_KEY` | Bắt buộc, không mặc định | Secret Flask session |
| `DATABASE_URL` | Bắt buộc là URL PostgreSQL | SQLite được hỗ trợ ở local development |
| `PROVIDER_CREDENTIAL_KEY` | Bắt buộc | Key material ổn định riêng cho provider credential mã hóa |
| `VITE_FIREBASE_*` | Bắt buộc | Firebase browser config; cũng phải expose cho Vite build environment |
| `FIREBASE_CREDENTIALS_JSON`, `FIREBASE_CREDENTIALS` hoặc `GOOGLE_APPLICATION_CREDENTIALS` | Bắt buộc một biến | Firebase Admin credential |
| `AUTH_ALLOW_PUBLIC_SIGNIN` / `AUTH_ALLOWED_EMAIL_DOMAINS` / `AUTH_ALLOWED_EMAILS` | Bắt buộc policy rõ ràng | Kiểm soát Firebase user đã verify nào có thể tạo session |
| `RATE_LIMIT_BACKEND` / `REDIS_URL` | Bắt buộc `redis` và URL | Rate-limit state dùng chung trong production |
| `UPLOAD_STORAGE_DIR` | Cấu hình đường dẫn bền vững | Lưu file nguồn document/image local |
| `MAX_UPLOAD_MB` / `MAX_UPLOAD_STORAGE_MB_PER_USER` | Giới hạn tùy chọn | Dung lượng file và storage theo user |
| `CHAT_CONTEXT_WORKERS` / `CHAT_BACKGROUND_WORKERS` | Điều chỉnh theo DB/WSGI capacity | Pool context và automatic-memory có giới hạn |
| `RAG_ENABLED` / `RAG_TOP_K` | Tùy chọn | Bật/tắt retrieval và số kết quả |
| `VECTOR_STORE` | Thông thường là `pgvector` | Dùng `simple` cho Python scan cũ |
| `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` | Cấu hình semantic provider khi cần | Hash embedding `local` là mặc định offline; hỗ trợ `openai` và `openai-compatible` |
| `EMBEDDING_DIMENSIONS` | Phải khớp schema và provider | Mặc định `256`; đổi dimension cần migrate/reindex |
| `EMBEDDING_API_KEY` / `EMBEDDING_BASE_URL` | Bắt buộc cho remote embedding | Endpoint embedding OpenAI-compatible |
| `RAG_RETRIEVAL_MODE` / `RAG_CANDIDATE_K` | Tùy chọn | Mặc định `hybrid`; kiểm soát candidate có giới hạn |
| `RAG_HYBRID_SEMANTIC_WEIGHT` / `RAG_MIN_RELEVANCE_SCORE` | Tùy chọn | Hybrid weighting và relevance filtering |
| `RAG_MAX_*` / `RAG_INGESTION_TIMEOUT_SECONDS` | Khuyến nghị | Giới hạn trang, ký tự, chunk, token và thời gian xử lý |
| `PGVECTOR_INDEX_TYPE` / biến tuning index | Tùy chọn | HNSW mặc định hoặc cấu hình index IVFFlat |

Đổi `PROVIDER_CREDENTIAL_KEY` khi chưa có quy trình rotation sẽ khiến provider key đã lưu không thể giải mã. Đổi model hoặc dimension embedding yêu cầu reindex các chunk hiện có.

## Chạy local

### Flask backend và workspace chat

```powershell
cd chatbot-simple
.\venv\Scripts\Activate.ps1
python app.py
```

Mở `http://127.0.0.1:5000`.

| Route | Mục đích |
| --- | --- |
| `/` | Landing React đã build hoặc Jinja fallback |
| `/login` / `/register` | Trang xác thực Firebase |
| `/chat` | Workspace chat cần xác thực |
| `/health` | Liveness response và tên environment |
| `/ready` | Database readiness qua `SELECT 1` |

### Vite development server

Vite proxy mặc định chuyển sang Flask ở cổng `5001`, trong khi `python app.py` mặc định chạy ở `5000`. Hãy trỏ proxy tới backend đang chạy:

```powershell
cd chatbot-dashboard
$env:VITE_FLASK_PROXY_TARGET='http://127.0.0.1:5000'
npm run dev
```

Trên macOS/Linux, dùng `VITE_FLASK_PROXY_TARGET=http://127.0.0.1:5000 npm run dev`.

### Database migration

```powershell
cd chatbot-simple
alembic upgrade head
```

Với PostgreSQL, hãy bật extension `vector` và đặt embedding dimension cuối cùng trước khi chạy pgvector migration:

```powershell
$env:DATABASE_URL='postgresql+psycopg2://user:password@localhost:5432/nexa'
$env:EMBEDDING_DIMENSIONS='256'
$env:PGVECTOR_INDEX_TYPE='hnsw'
alembic upgrade head
```

Dùng dimension thật của remote provider thay `256` khi cấu hình semantic embedding. Reindex các chunk hiện có bằng `python scripts/reindex_embeddings.py --user-id <firebase-user-id> --apply` sau khi đã duyệt thay đổi model/dimension; xem [`docs/RAG_RETRIEVAL.md`](docs/RAG_RETRIEVAL.md).

## Kiểm thử

Đã xác minh vào 2026-07-17 với Python 3.10.11 và pytest 8.3.4: **162 test đã pass** trên các nhóm xác thực, cô lập tenant, điều phối provider, memory, upload, lưu trạng thái streaming, RAG, citation, evaluation và render frontend.

```powershell
cd chatbot-simple
$env:PYTHONPATH='.'
python -m pytest -q -p no:cacheprovider
```

Kết quả mới nhất: **162 passed với 116 warnings**. Warning tập trung ở các đường credential fallback cho local và scoped-session reconfiguration được các test kích hoạt.

Các khu vực được bao phủ gồm:

- Firebase token/session policy, CSRF, origin và rate-limit.
- Cross-user isolation cho conversations, providers, memories, documents, chunks, attachments và RAG.
- Provider payload, model normalization, key encryption và provider routing mock.
- Upload content validation, filename thù địch, PDF safety, quota và source-file ownership.
- Streaming persistence, disconnect/error, conversation summary và context assembly.
- Chunking RAG, hybrid retrieval, nhiều tài liệu, ranh giới prompt, citation và evaluation report.
- Render Markdown/citation static chat qua các pytest case dùng Node.

Production build của landing React cũng đã được xác minh vào 2026-07-17:

```powershell
cd chatbot-dashboard
npm run build -- --outDir "$env:TEMP\nexa-readme-build" --emptyOutDir
```

Kết quả: **build thành công sau khi transform 2.048 module**. Vite báo một cảnh báo về kích thước chunk `three-vendor` đã minify.

Provider bên ngoài và Firebase được mock trong automated suite; hạ tầng live được xác thực tại môi trường triển khai đích. React unit/E2E coverage và CI quality gate là các bước tiếp theo trong roadmap.

## Triển khai

Nexa có thể triển khai như ứng dụng Flask/Gunicorn với PostgreSQL, pgvector, Redis, Firebase và source-file storage bền vững. Sau khi build landing React và áp dụng database migration, chạy ứng dụng WSGI bằng:

```bash
cd chatbot-simple
gunicorn app:app
```

Production mode kiểm tra các điều sau khi startup:

- `DATABASE_URL` PostgreSQL.
- Redis-backed rate limiting với `RATE_LIMIT_BACKEND=redis` và `REDIS_URL`.
- `SECRET_KEY` không mặc định và `PROVIDER_CREDENTIAL_KEY` riêng.
- Firebase browser configuration và Firebase Admin credential.
- Public sign-in policy rõ ràng hoặc email allowlist.

Dùng `/health` cho liveness và `/ready` cho database readiness. Người vận hành chịu trách nhiệm áp dụng Alembic migration, bật extension `vector` của PostgreSQL, cung cấp storage bền vững tại `UPLOAD_STORAGE_DIR` và xác thực Firebase/provider live. Asset React và Flask route hiện dùng same-origin path; triển khai frontend tách riêng cần cấu hình reverse proxy tương ứng.

Mô hình triển khai hiện tại được tối ưu cho một instance tự host với persistent mounted volume. Docker packaging, CI automation, shared object storage, hướng dẫn multi-instance deployment và ví dụ public deployment là các cột mốc tiếp theo.

## Quyết định kỹ thuật

Nexa được thiết kế dựa trên các trade-off thực tế: giúp local development dễ tiếp cận, giữ quyền kiểm soát rõ ràng với pipeline RAG và tạo lộ trình tiến tới hạ tầng production.

| Quyết định | Lý do tôi chọn | Trade-off |
| --- | --- | --- |
| Flask/WSGI với provider iterator đồng bộ | Giữ NDJSON streaming và provider-adapter contract | Stream dài chiếm WSGI worker, nên worker capacity cần phù hợp với concurrency dự kiến |
| Đọc các nguồn context độc lập đồng thời | Chồng thời gian chuẩn bị history, memory và RAG để giảm độ trễ first-token mà không đổi thứ tự prompt | Worker count phải phù hợp SQLAlchemy và Gunicorn capacity |
| SQLAlchemy session riêng cho mỗi context worker | Giữ session state không thread-safe được cô lập | Mỗi chat request có thể dùng nhiều lượt đọc và connection đồng thời hơn |
| PostgreSQL + pgvector | Giữ dữ liệu ownership quan hệ và vector retrieval trong một persistence layer | Embedding dimension và vector index cần migration, reindex có chủ đích |
| Local hash embedding mặc định | Cung cấp development/evaluation xác định, offline và không tốn phí | Đây là baseline lexical; deployment semantic cần remote embedding |
| Remote embedding OpenAI-compatible | Hỗ trợ semantic provider cấu hình được với batch và HTTP pool | Văn bản tài liệu được gửi tới provider đã cấu hình và cần quản trị credential, quyền riêng tư, chi phí |
| BM25 hybrid rerank trên candidate có giới hạn | Bổ sung bằng chứng lexical mà không cần managed service | BM25 chỉ rerank tập candidate đã retrieval |
| Landing React + chat server-rendered | Kết hợp bề mặt public chỉn chu với workspace Flask đã ổn định | Hai frontend stack có concern environment/build riêng |
| Lưu source file local | Giữ việc triển khai local và single-instance đơn giản | Scale ngang cần shared object storage |

## Phạm vi hiện tại

Nexa hiện hướng tới các workspace tự host, đa người dùng và triển khai single-instance. Cấu hình hướng production kết hợp Flask/Gunicorn, PostgreSQL/pgvector, Redis, Firebase và persistent file storage, đồng thời vẫn giữ SQLite cùng embedding xác định cho local development.

Các ranh giới chính của bản hiện tại là:

- Source document được lưu trên local filesystem thay vì shared object storage.
- Ingestion tài liệu và các hook background cho memory/summary chạy trong application process thay vì durable worker queue.
- Baseline đã công bố là evaluation local xác định; benchmark semantic thực tế là cột mốc đánh giá tiếp theo.
- Mỗi tài khoản có workspace cá nhân được cô lập; organization workspace và shared administration chưa thuộc phạm vi bản hiện tại.

## Roadmap

- Công bố benchmark semantic RAG có version trên tài liệu đa ngôn ngữ thực tế, gồm review citation và câu trả lời sinh.
- Đo retrieval pgvector và chuẩn bị context đồng thời ở quy mô đại diện, gồm độ trễ p50/p95 và metadata chi phí request.
- Chuyển ingestion tài liệu sang durable background queue và thêm shared object storage cho deployment nhiều instance.
- Thêm React unit/E2E coverage, sau đó áp dụng CI quality gate cho backend test và frontend build.
- Công bố ví dụ Docker và platform deployment.
- Thêm OCR cho tài liệu scan và đánh giá learned reranker trên golden dataset.
- Thêm provider-key rotation và hướng dẫn secret management theo deployment.
- Công bố hosted demo và GIF tương tác ngắn gọn.

## Credits

Được xây dựng bởi **Vu Duc Quang** như một dự án không gian làm việc AI engineering và full-stack.

Nexa được phát hành theo [MIT License](LICENSE) và sử dụng các công cụ mã nguồn mở trong hệ sinh thái Flask, React, Firebase, SQLAlchemy, Alembic, pgvector, HTTPX, KaTeX và Vite.
