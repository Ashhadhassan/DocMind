"""Retrieval evaluation: hit rate at k=3 (recall@3) on a synthetic policy PDF.

For each of 10 questions, a query counts as a hit if the expected answer sentence
appears in any of the top-3 retrieved chunks. With one relevant passage per
question this equals recall@3.

WARNING: this script DROPS and recreates all DocMind tables. It refuses to run
unless DOCMIND_EVAL_RESET=1 is set and DATABASE_URL points at a local host or a
database whose name contains "test" or "eval".
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import asyncio
import fitz
import uuid
import hashlib
from sqlalchemy import text
from sqlalchemy.engine import make_url
from config import settings
from database import engine, AsyncSessionLocal
import models
from services.ingestion import process_document
from services.retrieval import retrieve_chunks

qa_pairs = [
    ("What is the company policy on remote work?", "Employees may work remotely up to two days a week."),
    ("How many vacation days do employees get?", "Employees are entitled to 20 days of paid vacation per year."),
    ("What is the core working hours?", "Core working hours are between 10:00 AM and 3:00 PM."),
    ("Is there a dress code?", "The company has a casual dress code policy."),
    ("What is the policy for sick leave?", "Employees have 10 days of paid sick leave annually."),
    ("How is performance evaluated?", "Performance is evaluated bi-annually in June and December."),
    ("What are the office hours?", "The office is open from 8:00 AM to 6:00 PM."),
    ("Are pets allowed in the office?", "Yes, well-behaved pets are allowed on Fridays."),
    ("What is the maternity leave policy?", "Maternity leave is 16 weeks of fully paid leave."),
    ("Is there a budget for professional development?", "Each employee has a $1000 annual budget for training.")
]

def create_test_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    
    y = 50
    for q, a in qa_pairs:
        page.insert_text((50, y), f"{q}", fontsize=12)
        y += 20
        page.insert_text((50, y), f"{a}", fontsize=12)
        y += 30
        
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes

TOP_K = 3
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "db", "postgres"}


def check_reset_allowed(database_url: str) -> None:
    """Refuse to wipe a database unless explicitly allowed and it looks local/test."""
    if os.environ.get("DOCMIND_EVAL_RESET") != "1":
        sys.exit(
            "Refusing to run: this script drops all tables. "
            "Set DOCMIND_EVAL_RESET=1 to confirm."
        )
    url = make_url(database_url)
    host = (url.host or "").lower()
    db_name = (url.database or "").lower()
    if host not in LOCAL_HOSTS and "test" not in db_name and "eval" not in db_name:
        sys.exit(
            f"Refusing to run against host '{host}' / database '{db_name}': "
            "use a local host or a database name containing 'test' or 'eval'."
        )


async def setup_db():
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(models.Base.metadata.drop_all)
        await conn.run_sync(models.Base.metadata.create_all)

async def run_eval():
    check_reset_allowed(settings.database_url)
    await setup_db()
    
    tenant_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    
    async with AsyncSessionLocal() as db:
        api_key_hash = hashlib.sha256(b"test_key").hexdigest()
        tenant = models.Tenant(id=tenant_id, api_key=api_key_hash, name="Test Tenant")
        db.add(tenant)
        
        doc = models.Document(id=doc_id, tenant_id=tenant_id, filename="company_policy.pdf", status="pending")
        db.add(doc)
        await db.commit()
        
    pdf_bytes = create_test_pdf()
    
    async with AsyncSessionLocal() as db:
        print("Ingesting document...")
        await process_document(doc_id, tenant_id, pdf_bytes, "company_policy.pdf", db)
        print("Ingestion complete.")
        
    hits = 0
    total = len(qa_pairs)
    
    async with AsyncSessionLocal() as db:
        for q, a in qa_pairs:
            print(f"Querying: {q}")
            chunks = await retrieve_chunks(q, tenant_id, db, top_k=TOP_K)
            
            found = False
            for chunk in chunks:
                if a in chunk.content:
                    found = True
                    break
                    
            if found:
                hits += 1
                print(" -> HIT")
            else:
                print(" -> MISS")
                
    hit_rate = hits / total
    print(f"\nHit rate@{TOP_K} (recall@{TOP_K}): {hit_rate:.2f} ({hits}/{total})")

if __name__ == "__main__":
    asyncio.run(run_eval())
