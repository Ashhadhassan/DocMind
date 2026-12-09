# DocMind: Multi-Tenant Document Retrieval API

[![CI](https://github.com/Ashhadhassan/DocMind/actions/workflows/ci.yml/badge.svg)](https://github.com/Ashhadhassan/DocMind/actions/workflows/ci.yml)

A multi-tenant retrieval service built with FastAPI, PostgreSQL and pgvector. Tenants upload PDFs, which are chunked and embedded locally with `sentence-transformers` (`all-MiniLM-L6-v2`), then query them with semantic search scoped to their own tenant.

Answers are **extractive**: the API returns the most relevant passages with citations (document, chunk, page). There is no LLM in the loop, so nothing leaves the machine and no API key is needed.

## Architecture

```mermaid
flowchart LR
    C[Client / static UI] -->|X-API-Key| A[FastAPI]
    A --> AU[Auth: SHA-256 key lookup]
    AU --> RL[Rate limiter: in-memory token bucket per tenant]
    RL -->|POST /ingest| BG[BackgroundTasks]
    BG --> IN[Ingestion: PyMuPDF parse, chunk, embed]
    RL -->|POST /query| RT[Retrieval: embed query, cosine search]
    RT --> GEN[Extractive answer + citations]
    IN --> DB[(PostgreSQL + pgvector)]
    RT --> DB
```

| Component | File | Role |
|---|---|---|
| API & routing | `main.py` | Endpoints, error handlers, CORS, serves `static/index.html` at `/` |
| Config | `config.py` | Settings from env / `.env` via `pydantic-settings` |
| Auth | `core/auth.py` | Hashes `X-API-Key` with SHA-256 and looks up the tenant |
| Rate limiting | `core/rate_limit.py` | Token bucket per tenant (10/min ingest, 30/min query) |
| Background ingest | `core/background.py` | Runs ingestion after the 202 response, tracks document status |
| Ingestion | `services/ingestion.py` | PDF text extraction, 500-char chunks with 50-char overlap, embeddings |
| Retrieval | `services/retrieval.py` | Cosine distance (`<=>`) search filtered by `tenant_id` |
| Generation | `services/generation.py` | Formats top chunks into an answer with citations |

**Data model.** `tenants` (hashed API key), `documents` (per-tenant, status `pending` / `processing` / `completed` / `failed`) and `chunks` (text, `VECTOR(384)` embedding, page number, source filename). Every chunk carries `tenant_id`, and every query filters on it.

**Request flow.**
1. `POST /ingest` validates the upload (PDF only, 50 MB max), stores a `pending` document and returns `202` immediately.
2. A background task parses the PDF, chunks and embeds it, writes the chunks and marks the document `completed` (or `failed`).
3. `POST /query` embeds the question, fetches the `top_k` nearest chunks for that tenant and returns them as an extractive answer with citations.

Embedding calls run in a worker thread (`asyncio.to_thread`) so model inference does not block the event loop.

## Running with Docker

```bash
cp .env.example .env
# optional, for local testing: set DOCMIND_SEED_DEV_TENANT=true in .env
docker compose up --build
```

This starts `pgvector/pgvector:pg16` (with the `vector` extension created on first start) and the API on http://localhost:8000. The first ingest or query downloads the embedding model into a named volume.

## Running locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then edit DATABASE_URL
uvicorn main:app --reload
```

You need PostgreSQL with the `pgvector` extension enabled (`CREATE EXTENSION vector;`).

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/ragservice` | Database connection |
| `DOCMIND_CORS_ORIGINS` | empty | Comma-separated browser origins allowed by CORS. Empty means same-origin only (the bundled UI does not need CORS). |
| `DOCMIND_SEED_DEV_TENANT` | `false` | **Development only.** When `true`, creates a "Test Tenant" with API key `test-api-key-123` on startup. Leave it off anywhere reachable by others. |

There is no tenant-management endpoint yet. Outside development, insert tenants directly with the SHA-256 hex digest of their key in `tenants.api_key`.

## Usage

The examples assume `DOCMIND_SEED_DEV_TENANT=true`.

```bash
curl -X POST "http://localhost:8000/ingest" \
     -H "X-API-Key: test-api-key-123" \
     -F "file=@sample.pdf;type=application/pdf"

curl -X POST "http://localhost:8000/query" \
     -H "X-API-Key: test-api-key-123" \
     -H "Content-Type: application/json" \
     -d '{"query": "What is the policy?", "top_k": 3}'
```

A minimal browser UI is served at `/`.

## Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

The tests mock the embedding model and the database, so they run without PostgreSQL. CI runs them on every push.

## Retrieval evaluation

`scripts/eval.py` builds a one-page synthetic policy PDF with 10 question/answer pairs, ingests it, and reports **hit rate@3 (recall@3)**: the share of questions whose expected answer sentence appears in the top 3 retrieved chunks. It is a smoke test on a tiny synthetic document, not a benchmark.

The script **drops and recreates all tables**, so it refuses to run unless `DOCMIND_EVAL_RESET=1` is set and `DATABASE_URL` points to a local host or a database whose name contains `test` or `eval`:

```bash
DOCMIND_EVAL_RESET=1 DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/docmind_eval python scripts/eval.py
```

## Design decisions

- **pgvector** stores relational data and vectors in one database, so there is no separate vector store to run.
- **FastAPI `BackgroundTasks`** handle ingestion without Celery/Redis. Jobs run in the API process and are lost if it restarts.
- **Fixed-size chunking with overlap** (500 / 50 characters) is simple and predictable for PDFs.
- **Extractive answers** keep the service local and free to run.

## Limitations

- Rate limiting is in memory: it resets on restart and is not shared across instances (a distributed setup would need Redis or similar).
- Background ingestion is not durable; there is no retry queue.
- Answers are retrieved passages, not synthesized prose.
- Tables are created with `create_all` on startup; there are no migrations yet.

## License

[MIT](LICENSE)
