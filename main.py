import os
import uuid
import logging
import hashlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from config import settings
from database import engine, get_db
from models import Base, Tenant, Document
from schemas import QueryRequest, QueryResponse, IngestResponse
from core.auth import get_current_tenant
from core.rate_limit import create_rate_limiter
from core.background import process_document_background
from services.retrieval import retrieve_chunks
from services.generation import generate_answer

logging.basicConfig(
    level=logging.INFO,
    format='{"time": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s", "logger": "%(name)s"}'
)
logger = logging.getLogger("rag-service")

MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    if settings.seed_dev_tenant:
        await seed_dev_tenant()

    yield


DEV_API_KEY = "test-api-key-123"


async def seed_dev_tenant():
    """Create a development tenant. Only runs when DOCMIND_SEED_DEV_TENANT is set."""
    logger.warning("DOCMIND_SEED_DEV_TENANT is enabled: seeding the development API key. Do not use in production.")
    async for db in get_db():
        test_api_key = DEV_API_KEY
        hashed_key = hashlib.sha256(test_api_key.encode("utf-8")).hexdigest()
        
        result = await db.execute(select(Tenant).where(Tenant.api_key == hashed_key))
        tenant = result.scalar_one_or_none()
        
        if not tenant:
            tenant = Tenant(
                id=uuid.uuid4(),
                api_key=hashed_key,
                name="Test Tenant"
            )
            db.add(tenant)
            await db.commit()
        break

app = FastAPI(
    title="DocMind — Multi-Tenant RAG API",
    description="Multi-tenant RAG API with pgvector",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key"],
)

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    error_id = str(uuid.uuid4())
    logger.error(f"[{error_id}] Unhandled exception: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "error_code": "INTERNAL_ERROR", "request_id": error_id}
    )

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, str):
        detail = {"detail": detail, "error_code": "HTTP_ERROR"}
    return JSONResponse(
        status_code=exc.status_code,
        content=detail,
        headers=exc.headers
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=400,
        content={"detail": "Validation error", "error_code": "VALIDATION_ERROR", "errors": exc.errors()}
    )

ingest_limiter = create_rate_limiter(max_requests=10, window_seconds=60)
query_limiter = create_rate_limiter(max_requests=30, window_seconds=60)

@app.post("/ingest", status_code=202, response_model=IngestResponse, dependencies=[Depends(ingest_limiter)])
async def ingest_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db)
):
    if not file.filename or not file.filename.lower().endswith(".pdf") or file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail={"detail": "Only PDF files are supported", "error_code": "BAD_REQUEST"})
    
    if file.size and file.size > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail={"detail": "File too large. Maximum size is 50MB.", "error_code": "FILE_TOO_LARGE"})
        
    content = await file.read()
    
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail={"detail": "File too large. Maximum size is 50MB.", "error_code": "FILE_TOO_LARGE"})
        
    doc_id = uuid.uuid4()
    
    doc = Document(
        id=doc_id,
        tenant_id=tenant.id,
        filename=file.filename,
        status="pending"
    )
    db.add(doc)
    await db.commit()
    
    background_tasks.add_task(
        process_document_background,
        str(tenant.id),
        str(doc_id),
        content,
        file.filename
    )
    
    return IngestResponse(
        document_id=doc_id,
        status="pending",
        message="Document accepted for processing."
    )

@app.post("/query", response_model=QueryResponse, dependencies=[Depends(query_limiter)])
async def query_documents(
    request: QueryRequest,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db)
):
    req_id = str(uuid.uuid4())
    logger.info(f"[{req_id}] Query received from tenant {tenant.id}: {request.query}")
    
    response = await generate_answer(request.query, tenant.id, db, request.top_k)
    return response

@app.get("/")
async def serve_frontend():
    html_path = os.path.join(os.path.dirname(__file__), "static", "index.html")
    if not os.path.exists(html_path):
        raise HTTPException(status_code=404, detail={"detail": "Frontend not found", "error_code": "NOT_FOUND"})
    return FileResponse(html_path)
