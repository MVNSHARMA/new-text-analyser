"""RAG endpoints: grounded document Q&A with verified citations, chunk inspection, deletion, backend status."""
from __future__ import annotations
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.deps import rate_limit, require_auth
from app.rag.llm import LLMUnavailable
from app.rag.service import NotFound, get_service

router = APIRouter(prefix="/api/rag", tags=["RAG"])

class HistoryMessage(BaseModel):
    role: str
    content: str

class AskRequest(BaseModel):
    document_id: str = Field(..., min_length=1, max_length=80)
    question: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=10)
    history: List[HistoryMessage] = []

@router.post("/ask")
def ask(req: AskRequest, user_id: str = Depends(require_auth)) -> Dict[str, Any]:
    rate_limit(user_id, "rag-ask", 30, 60)
    try:
        return get_service().ask(req.document_id, req.question, user_id, req.top_k, [m.model_dump() for m in req.history])
    except NotFound:
        raise HTTPException(status_code=404, detail="Document not found. Re-upload it to enable document Q&A.")
    except LLMUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@router.get("/documents/{document_id}/chunks")
def chunks(document_id: str, user_id: str = Depends(require_auth)) -> Dict[str, Any]:
    try: return {"document_id": document_id, "chunks": get_service().get_chunks(document_id, user_id)}
    except NotFound: raise HTTPException(status_code=404, detail="Document not found.")

@router.delete("/documents/{document_id}")
def delete_document(document_id: str, user_id: str = Depends(require_auth)) -> Dict[str, str]:
    try: get_service().delete(document_id, user_id)
    except NotFound: raise HTTPException(status_code=404, detail="Document not found.")
    return {"status": "deleted"}

@router.get("/status")
def status(user_id: str = Depends(require_auth)) -> Dict[str, Any]:
    return get_service().status()
