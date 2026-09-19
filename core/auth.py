import hashlib
from fastapi import Header, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from database import get_db
from models import Tenant

async def get_current_tenant(
    x_api_key: str = Header(..., alias="X-API-Key", description="API Key for tenant authentication"),
    db: AsyncSession = Depends(get_db)
) -> Tenant:
    if not x_api_key:
        raise HTTPException(
            status_code=401,
            detail={"detail": "Invalid or missing API key", "error_code": "UNAUTHORIZED"}
        )
    
    hashed_key = hashlib.sha256(x_api_key.encode("utf-8")).hexdigest()
    
    result = await db.execute(select(Tenant).where(Tenant.api_key == hashed_key))
    tenant = result.scalar_one_or_none()
    
    if not tenant:
        # Fallback check for unhashed keys
        result = await db.execute(select(Tenant).where(Tenant.api_key == x_api_key))
        tenant = result.scalar_one_or_none()
        
    if not tenant:
        raise HTTPException(
            status_code=401,
            detail={"detail": "Invalid or missing API key", "error_code": "UNAUTHORIZED"}
        )
        
    return tenant
