import asyncio
import fitz
import io
from uuid import UUID
from typing import List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import update
import models
from sentence_transformers import SentenceTransformer

_model = None

def get_embedding_model():
    global _model
    if _model is None:
        _model = SentenceTransformer('all-MiniLM-L6-v2')
    return _model

def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
    chunks = []
    start = 0
    text_len = len(text)
    while start < text_len:
        end = start + chunk_size
        chunks.append(text[start:end])
        if end >= text_len:
            break
        start += chunk_size - overlap
    return chunks

async def process_document(document_id: UUID, tenant_id: UUID, file_content: bytes, filename: str, db: AsyncSession):
    try:
        pdf = fitz.open(stream=file_content, filetype="pdf")
        
        all_chunks = []
        chunk_idx = 0
        
        for page_num in range(len(pdf)):
            page = pdf[page_num]
            text = page.get_text()
            if not text.strip():
                continue
                
            page_chunks = chunk_text(text)
            for chunk_text_content in page_chunks:
                if len(chunk_text_content.strip()) < 10:
                    continue
                    
                all_chunks.append({
                    "content": chunk_text_content,
                    "page_number": page_num + 1,
                    "chunk_index": chunk_idx
                })
                chunk_idx += 1
                
        if all_chunks:
            model = get_embedding_model()
            texts_to_embed = [c["content"] for c in all_chunks]
            # encode() is CPU-bound; run it in a worker thread so the event loop stays responsive
            embeddings = await asyncio.to_thread(model.encode, texts_to_embed)
            
            db_chunks = []
            for i, chunk_data in enumerate(all_chunks):
                db_chunks.append(
                    models.Chunk(
                        document_id=document_id,
                        tenant_id=tenant_id,
                        chunk_index=chunk_data["chunk_index"],
                        content=chunk_data["content"],
                        embedding=embeddings[i].tolist(),
                        page_number=chunk_data["page_number"],
                        source_filename=filename
                    )
                )
                
            db.add_all(db_chunks)
            
        await db.execute(
            update(models.Document).where(models.Document.id == document_id).values(status="completed")
        )
        await db.commit()
    except Exception as e:
        await db.rollback()
        await db.execute(
            update(models.Document).where(models.Document.id == document_id).values(status="failed")
        )
        await db.commit()
        raise e
