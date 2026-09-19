import time
import asyncio
from typing import Dict, Tuple
from fastapi import Request, HTTPException, Depends
from core.auth import get_current_tenant
from models import Tenant

class TokenBucketRateLimiter:
    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.buckets: Dict[str, Tuple[float, float]] = {}
        self.lock = asyncio.Lock()

    async def __call__(self, request: Request, tenant: Tenant = Depends(get_current_tenant)):
        tenant_id = str(tenant.id)
        now = time.time()
        
        async with self.lock:
            if tenant_id not in self.buckets:
                self.buckets[tenant_id] = (float(self.max_requests - 1), now)
                return True
            
            tokens, last_update = self.buckets[tenant_id]
            time_passed = now - last_update
            rate = self.max_requests / self.window_seconds
            tokens = min(float(self.max_requests), tokens + time_passed * rate)
            
            if tokens >= 1:
                self.buckets[tenant_id] = (tokens - 1, now)
                return True
            else:
                retry_after = int((1 - tokens) / rate) + 1
                raise HTTPException(
                    status_code=429,
                    detail={"detail": "Rate limit exceeded", "error_code": "RATE_LIMITED"},
                    headers={"Retry-After": str(retry_after)}
                )

def create_rate_limiter(max_requests: int, window_seconds: int):
    limiter = TokenBucketRateLimiter(max_requests, window_seconds)
    return limiter
