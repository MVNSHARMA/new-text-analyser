"""Environment-driven settings (read at call time so tests can override them)."""
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[2]

@dataclass(frozen=True)
class Settings:
    data_dir: Path
    database_url: str            # "" -> SQLite file in data_dir; "postgresql://..." -> PostgreSQL
    embedding_backend: str       # auto | sentence-transformers | hashing
    embedding_model: str
    vector_backend: str          # auto | faiss | numpy
    groq_model: str
    groq_fallback_models: tuple
    extraction_mode: str         # chunked | truncated
    chunk_target_chars: int
    chunk_max_chars: int
    extract_window_chars: int
    top_k: int
    min_dense_score: float
    similarity_backend: str      # hybrid | tfidf
    rag_enabled: bool

def get_settings() -> Settings:
    e = os.environ.get
    data_dir = Path(e("LEXANALYZE_DATA_DIR", str(_BACKEND_DIR / "data")))
    fb = tuple(m.strip() for m in e("GROQ_FALLBACK_MODELS", "").split(",") if m.strip())
    return Settings(
        data_dir=data_dir,
        database_url=e("DATABASE_URL", "").strip(),
        embedding_backend=e("EMBEDDING_BACKEND", "auto").lower(),
        embedding_model=e("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
        vector_backend=e("VECTOR_BACKEND", "auto").lower(),
        groq_model=e("GROQ_MODEL", "llama-3.3-70b-versatile"),
        groq_fallback_models=fb,
        extraction_mode=e("EXTRACTION_MODE", "chunked").lower(),
        chunk_target_chars=int(e("CHUNK_TARGET_CHARS", "1000")),
        chunk_max_chars=int(e("CHUNK_MAX_CHARS", "1600")),
        extract_window_chars=int(e("EXTRACT_WINDOW_CHARS", "6000")),
        top_k=int(e("RAG_TOP_K", "5")),
        min_dense_score=float(e("RAG_MIN_DENSE_SCORE", "0.05")),
        similarity_backend=e("SIMILARITY_BACKEND", "hybrid").lower(),
        rag_enabled=e("RAG_ENABLED", "1").lower() not in ("0", "false", "no"),
    )
