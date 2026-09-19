import logging
import uuid
from database import AsyncSessionLocal
from models import Document
from services.ingestion import process_document

logger = logging.getLogger(__name__)

async def process_document_background(tenant_id: str, document_id: str, file_content: bytes, filename: str):
    doc_uuid = uuid.UUID(document_id)
    tenant_uuid = uuid.UUID(tenant_id)
    try:
        async with AsyncSessionLocal() as db:
            doc = await db.get(Document, doc_uuid)
            if doc:
                doc.status = "processing"
                await db.commit()
            else:
                logger.error(f"Document {document_id} not found.")
                return
            
            try:
                await process_document(doc_uuid, tenant_uuid, file_content, filename, db)
            except Exception as e:
                logger.error(f"Error processing document {document_id} for tenant {tenant_id}: {str(e)}", exc_info=True)
                doc = await db.get(Document, doc_uuid)
                if doc:
                    doc.status = "failed"
                    await db.commit()
    except Exception as e:
        logger.error(f"Critical error in background task for doc {document_id}: {str(e)}", exc_info=True)
