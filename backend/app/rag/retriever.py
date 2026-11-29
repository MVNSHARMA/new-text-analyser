"""Hybrid retriever: dense (embedding) + BM25 lexical, fused with reciprocal-rank fusion (RRF)."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import numpy as np
from .bm25 import BM25
from .embeddings import Embedder
from .vector_store import VectorIndex

@dataclass
class Hit:
    id: str
    score: float                 # fused (RRF) score, or the single-mode score
    dense: float = 0.0           # cosine similarity (0 if not retrieved by dense)
    bm25: float = 0.0
    rank: int = 0

class HybridRetriever:
    def __init__(self, ids: List[str], texts: List[str], embedder: Embedder, index: Optional[VectorIndex] = None,
                 vector_backend: str = "auto"):
        self.ids, self.texts, self.embedder = ids, texts, embedder
        if index is None:
            index = VectorIndex(embedder.dim, vector_backend, embedder.name)
            index.add(ids, embedder.embed(texts))
        elif index.embedder_name and index.embedder_name != embedder.name:
            raise ValueError(f"index was built with '{index.embedder_name}', current embedder is '{embedder.name}'")
        self.index = index; self.bm25 = BM25(texts)
        self._pos = {i: n for n, i in enumerate(ids)}
    def search(self, query: str, k: int = 5, mode: str = "hybrid", rrf_k: int = 60, pool: int = 30) -> List[Hit]:
        if not self.ids or not query.strip(): return []
        dense = {i: s for i, s in self.index.search(self.embedder.embed([query])[0], pool)}
        lex = {self.ids[j]: s for j, s in self.bm25.search(query, pool)}
        if mode == "dense": ranked = sorted(dense, key=lambda i: -dense[i]); fused = {i: dense[i] for i in ranked}
        elif mode == "bm25": ranked = sorted(lex, key=lambda i: -lex[i]); fused = {i: lex[i] for i in ranked}
        else:
            d_rank = {i: r for r, i in enumerate(sorted(dense, key=lambda i: -dense[i]), 1)}
            l_rank = {i: r for r, i in enumerate(sorted(lex, key=lambda i: -lex[i]), 1)}
            fused = {i: (1 / (rrf_k + d_rank[i]) if i in d_rank else 0.0) + (1 / (rrf_k + l_rank[i]) if i in l_rank else 0.0)
                     for i in set(d_rank) | set(l_rank)}
            ranked = sorted(fused, key=lambda i: (-fused[i], self._pos[i]))
        return [Hit(i, fused[i], dense.get(i, 0.0), lex.get(i, 0.0), r) for r, i in enumerate(ranked[:k], 1)]
