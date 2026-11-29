"""Shared FastAPI dependencies: JWT auth and a small per-user rate limiter."""
from __future__ import annotations
import threading, time
from collections import defaultdict, deque
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.auth import verify_access_token

bearer_scheme = HTTPBearer(auto_error=False)

def require_auth(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> str:
    """Validates the JWT and returns the user id."""
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated.", headers={"WWW-Authenticate": "Bearer"})
    user_id = verify_access_token(credentials.credentials)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.", headers={"WWW-Authenticate": "Bearer"})
    return user_id

_hits: dict = defaultdict(deque); _lock = threading.Lock()
def rate_limit(user_id: str, bucket: str, max_calls: int = 30, window_s: int = 60) -> None:
    """Sliding-window limiter (in-memory, per process). Raises HTTP 429 when exceeded."""
    now = time.time(); key = (user_id, bucket)
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window_s: q.popleft()
        if len(q) >= max_calls: raise HTTPException(status_code=429, detail="Too many requests. Please slow down.")
        q.append(now)
