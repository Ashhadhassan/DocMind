from pydantic import BaseModel
from typing import List, Optional
from uuid import UUID

class IngestResponse(BaseModel):
    document_id: UUID
    status: str
    message: str

class Citation(BaseModel):
    document_id: UUID
    filename: str
    chunk_index: int
    content: str
    page_number: Optional[int] = None

class QueryRequest(BaseModel):
    query: str
    top_k: int = 3

class QueryResponse(BaseModel):
    answer: str
    citations: List[Citation]

class ErrorResponse(BaseModel):
    detail: str
