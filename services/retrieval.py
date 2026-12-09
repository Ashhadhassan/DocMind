import asyncio
from uuid import UUID
from typing import List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import models
from services.ingestion import get_embedding_model

async def retrieve_chunks(query: str, tenant_id: UUID, db: AsyncSession, top_k: int = 3) -> List[models.Chunk]:
    model = get_embedding_model()
    # encode() is CPU-bound; run it in a worker thread so the event loop stays responsive
    embeddings = await asyncio.to_thread(model.encode, [query])
    query_embedding = embeddings[0].tolist()
    
    # We use cosine distance (<=>). Lower distance means higher similarity.
    stmt = (
        select(models.Chunk)
        .where(models.Chunk.tenant_id == tenant_id)
        .order_by(models.Chunk.embedding.cosine_distance(query_embedding))
        .limit(top_k)
    )
    
    result = await db.execute(stmt)
    chunks = result.scalars().all()
    
    return list(chunks)
