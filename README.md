# DocMind — Multi-Tenant RAG-as-a-Service API

A high-performance, multi-tenant Retrieval-Augmented Generation (RAG) service built with FastAPI, PostgreSQL, and pgvector.

## Architecture

```text
Client -> FastAPI -> Auth Middleware -> Rate Limiter -> Service Layer (Ingest/Query) -> PostgreSQL (pgvector)
```

## Setup

1. **Install dependencies**:
   ```bash
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Database setup**:
   - Install PostgreSQL and `pgvector` extension.
   - Set environment variable: `DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/rag_db`

3. **Run the API**:
   ```bash
   uvicorn main:app --reload
   ```

## Usage

### Ingest a Document
```bash
curl -X POST "http://localhost:8000/ingest" \
     -H "X-API-Key: test-api-key-123" \
     -F "file=@sample.pdf"
```

### Query Documents
```bash
curl -X POST "http://localhost:8000/query" \
     -H "X-API-Key: test-api-key-123" \
     -H "Content-Type: application/json" \
     -d '{"query": "What is the policy?", "top_k": 3}'
```

## Key Decisions

- **pgvector**: We use PostgreSQL + pgvector for both relational data (tenants, documents) and vector search. It simplifies the stack by eliminating the need for a separate vector database.
- **Async Queue**: We use FastAPI's built-in `BackgroundTasks` for asynchronous ingestion to avoid the complexity of Celery/Redis for the MVP.
- **Chunking Strategy**: A fixed-size chunking with overlap offers a reliable balance between context preservation and granularity.
- **Extractive Generation**: Direct extraction instead of an external LLM keeps the application local and free to run.

## Evaluation
Run the evaluation script to test retrieval precision:
```bash
python scripts/eval.py
```

## Limitations
- In-memory rate limiting isn't persistent across multiple API instances (would need Redis for distributed setup).
- Extractive generation may lack the conversational fluency of a full LLM.
