"""Similar-case search over the bundled case corpus: hybrid (dense + BM25) with real embeddings, BM25 with the lexical
fallback embedder (mode="auto"). The legacy TF-IDF engine stays available (SIMILARITY_BACKEND=tfidf)."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from .config import get_settings
from .embeddings import get_embedder
from .retriever import HybridRetriever

_CORPUS = Path(__file__).resolve().parents[1] / "sample_data" / "sample_cases.json"
_cache: Dict[str, Any] = {}

def _load(embedder=None, corpus_path: Optional[Path] = None):
    s = get_settings(); emb = embedder or get_embedder(s.embedding_backend, s.embedding_model)
    key = (emb.name, str(corpus_path or _CORPUS))
    if key not in _cache:
        cases = json.loads(Path(corpus_path or _CORPUS).read_text(encoding="utf-8"))
        texts = [" ".join(filter(None, [c.get("text", ""), c.get("issue", ""), c.get("judgment_summary", "")])) for c in cases]
        ids = [str(i) for i in range(len(cases))]
        _cache[key] = (cases, HybridRetriever(ids, texts, emb, vector_backend=s.vector_backend))
    return _cache[key]

def rank_cases(query_text: str, issue: str = "", top_k: int = 3, mode: str = "auto", embedder=None, corpus_path=None) -> List[Dict[str, Any]]:
    cases, retr = _load(embedder, corpus_path)
    if mode == "auto":
        # With only the lexical fallback embedder, dense scores add noise (measured on the 60-query test: hybrid Hit@1 83.3%
        # vs BM25 91.7%), so use BM25; with real semantic embeddings use the dense+BM25 hybrid.
        mode = "bm25" if retr.embedder.name.startswith("hashing") else "hybrid"
    q = f"{issue} {issue} {query_text[:3000]}".strip()
    hits = retr.search(q, max(top_k * 3, 10), mode)
    max_bm = max((h.bm25 for h in hits), default=0.0) or 1.0
    out, seen = [], set()
    for h in hits:
        c = cases[int(h.id)]
        if c["title"] in seen: continue
        seen.add(c["title"])
        shown = 0.5 * max(h.dense, 0.0) + 0.5 * (h.bm25 / max_bm)      # interpretable 0-1 value; ranking uses the fused score
        out.append({"title": c["title"], "similarity_score": round(min(1.0, shown), 4),
                    "issue": c.get("issue", ""), "judgment_summary": c.get("judgment_summary", "")})
        if len(out) == top_k: break
    return out

def find_similar_cases(query_text: str, issue: str = "", top_k: int = 3):
    from ..schemas import SimilarCase
    return [SimilarCase(**r) for r in rank_cases(query_text, issue, top_k)]
