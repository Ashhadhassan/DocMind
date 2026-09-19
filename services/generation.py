from typing import List
import models
import schemas
from services.retrieval import retrieve_chunks
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import UUID

async def generate_answer(query: str, tenant_id: UUID, db: AsyncSession, top_k: int = 3) -> schemas.QueryResponse:
    chunks = await retrieve_chunks(query, tenant_id, db, top_k=top_k)
    
    if not chunks:
        return schemas.QueryResponse(
            answer="No relevant information found.",
            citations=[]
        )
        
    answer_parts = []
    citations = []
    
    for idx, chunk in enumerate(chunks, 1):
        answer_parts.append(f"From {chunk.source_filename or 'Unknown'} (Page {chunk.page_number}):\n{chunk.content.strip()}")
        citations.append(
            schemas.Citation(
                document_id=chunk.document_id,
                filename=chunk.source_filename or "Unknown",
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                page_number=chunk.page_number
            )
        )
        
    answer = "Based on the retrieved documents, here is the relevant information:\n\n" + "\n\n---\n\n".join(answer_parts)
    
    return schemas.QueryResponse(
        answer=answer,
        citations=citations
    )
