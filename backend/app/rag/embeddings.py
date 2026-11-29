"""
Embedding backends.
  * SentenceTransformerEmbedder - used when `sentence-transformers` is installed and the model can be loaded.
  * HashingEmbedder             - dependency-free fallback (signed feature hashing of word uni/bi-grams).
                                  It captures lexical overlap only, NOT semantics; use it for offline runs/tests.
Every index records the embedder name so an index is never queried with a different embedder.
"""
from __future__ import annotations
import logging, re, zlib
from typing import List, Protocol
import numpy as np

log = logging.getLogger("lexanalyze.rag")
_STOP = set("a an the of and or to in on for by with at from as is are was were be been it its this that these those which who whom "
            "what when where why how not no do does did has have had will would shall should can could may might under upon into than "
            "then there their they them he she his her we our you your i me my".split())

def tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+(?:[-'][a-z0-9]+)*", text.lower())

def content_tokens(text: str) -> List[str]:
    return [t for t in tokenize(text) if t not in _STOP and len(t) > 1]

class Embedder(Protocol):
    name: str
    dim: int
    def embed(self, texts: List[str]) -> np.ndarray: ...

class HashingEmbedder:
    def __init__(self, dim: int = 512):
        self.dim = dim; self.name = f"hashing-{dim}"
    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = content_tokens(text)
        feats = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
        counts: dict = {}
        for f in feats: counts[f] = counts.get(f, 0) + 1
        for f, c in counts.items():
            h = zlib.crc32(f.encode("utf-8"))
            idx, sign = h % self.dim, 1.0 if (h >> 31) & 1 else -1.0
            v[idx] += sign * (1.0 + np.log(c))
        n = np.linalg.norm(v)
        return v / n if n > 0 else v
    def embed(self, texts: List[str]) -> np.ndarray:
        if not texts: return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._vec(t) for t in texts]).astype(np.float32)

class SentenceTransformerEmbedder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer   # optional dependency
        self._m = SentenceTransformer(model_name)
        self.name = f"st:{model_name}"
        self.dim = int(self._m.get_sentence_embedding_dimension())
    def embed(self, texts: List[str]) -> np.ndarray:
        if not texts: return np.zeros((0, self.dim), dtype=np.float32)
        return np.asarray(self._m.encode(texts, normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)

_CACHE: dict = {}
def get_embedder(backend: str = "auto", model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> Embedder:
    key = (backend, model_name)
    if key in _CACHE: return _CACHE[key]
    emb = None
    if backend in ("auto", "sentence-transformers"):
        try:
            emb = SentenceTransformerEmbedder(model_name)
        except Exception as exc:  # not installed / model not downloadable
            if backend == "sentence-transformers":
                raise RuntimeError(f"EMBEDDING_BACKEND=sentence-transformers but it failed to load: {exc}") from exc
            log.warning("sentence-transformers unavailable (%s); falling back to the lexical HashingEmbedder", exc)
    if emb is None: emb = HashingEmbedder()
    _CACHE[key] = emb; return emb
