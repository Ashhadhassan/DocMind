import pytest
from unittest.mock import Mock, AsyncMock, patch
import uuid
from fastapi.testclient import TestClient
from fastapi import HTTPException
import sys

# Mock heavy dependencies that failed to install
sys.modules['sentence_transformers'] = Mock()
sys.modules['fitz'] = Mock()

# Patch the lifespan to avoid DB connection errors on startup
from contextlib import asynccontextmanager
@asynccontextmanager
async def mock_lifespan(app):
    yield

import main
main.app.router.lifespan_context = mock_lifespan

from config import settings
from services.ingestion import chunk_text
from core.rate_limit import TokenBucketRateLimiter
from database import get_db
from models import Tenant

@pytest.fixture
def test_client():
    app = main.app
    app.dependency_overrides.clear()
    with TestClient(app) as client:
        yield client

def test_config_loads():
    assert settings.database_url is not None

def test_chunk_text():
    text = "a" * 1000
    chunks = chunk_text(text, chunk_size=500, overlap=50)
    assert len(chunks) == 3
    assert len(chunks[0]) == 500

@pytest.mark.asyncio
async def test_rate_limiter():
    limiter = TokenBucketRateLimiter(max_requests=2, window_seconds=1)
    tenant = Mock()
    tenant.id = "test-tenant-123"
    request = Mock()
    
    await limiter(request, tenant)
    await limiter(request, tenant)
    
    with pytest.raises(HTTPException) as exc:
        await limiter(request, tenant)
    assert exc.value.status_code == 429

def test_frontend_loads(test_client):
    res = test_client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]

def test_auth_missing_key(test_client):
    res = test_client.post("/query", json={"query": "test", "top_k": 3})
    assert res.status_code == 400 # FastAPI Validation Error for missing header is mapped to 400 in main.py

def test_auth_invalid_key(test_client):
    # Mock DB to return None for tenant
    async def mock_get_db_session():
        db = AsyncMock()
        mock_result = Mock()
        mock_result.scalar_one_or_none.return_value = None
        db.execute.return_value = mock_result
        yield db
        
    main.app.dependency_overrides[get_db] = mock_get_db_session
    
    res = test_client.post("/query", headers={"x-api-key": "invalid-key"}, json={"query": "test", "top_k": 3})
    assert res.status_code == 401

def test_auth_valid_key_and_ingest_mock(test_client):
    # Mock DB to return a valid tenant
    async def mock_get_db_session():
        db = AsyncMock()
        mock_result = Mock()
        mock_result.scalar_one_or_none.return_value = Tenant(id=uuid.uuid4(), api_key="hashed", name="Test")
        db.execute.return_value = mock_result
        yield db
        
    main.app.dependency_overrides[get_db] = mock_get_db_session
    
    with patch("main.process_document_background", new_callable=Mock) as mock_bg_task:
        res = test_client.post(
            "/ingest",
            headers={"x-api-key": "valid-key"},
            files={"file": ("test.pdf", b"%PDF-1.4 dummy content", "application/pdf")}
        )
        assert res.status_code == 202
        assert "document_id" in res.json()

def test_query_mock(test_client):
    async def mock_get_db_session():
        db = AsyncMock()
        mock_result = Mock()
        mock_result.scalar_one_or_none.return_value = Tenant(id=uuid.uuid4(), api_key="hashed", name="Test")
        db.execute.return_value = mock_result
        yield db
        
    main.app.dependency_overrides[get_db] = mock_get_db_session
    
    with patch("main.generate_answer", new_callable=AsyncMock) as mock_generate:
        mock_generate.return_value = {"answer": "This is a mock answer.", "citations": []}
        
        res = test_client.post(
            "/query",
            headers={"x-api-key": "valid-key"},
            json={"query": "What is the policy?", "top_k": 3}
        )
        assert res.status_code == 200
        data = res.json()
        assert data["answer"] == "This is a mock answer."

def test_oversized_file_upload(test_client):
    async def mock_get_db_session():
        db = AsyncMock()
        mock_result = Mock()
        mock_result.scalar_one_or_none.return_value = Tenant(id=uuid.uuid4(), api_key="hashed", name="Test")
        db.execute.return_value = mock_result
        yield db
        
    main.app.dependency_overrides[get_db] = mock_get_db_session
    
    # Generate 51MB of dummy data
    dummy_pdf_content = b"%PDF-1.4 " + b"0" * (51 * 1024 * 1024)
    
    res = test_client.post(
        "/ingest",
        headers={"x-api-key": "valid-key"},
        files={"file": ("large.pdf", dummy_pdf_content, "application/pdf")}
    )
    assert res.status_code == 413
    assert res.json()["error_code"] == "FILE_TOO_LARGE"
