"""Vector indexes (cosine similarity on L2-normalised vectors). FAISS when available, numpy otherwise."""
from __future__ import annotations
import json, re
from pathlib import Path
from typing import List, Tuple
import numpy as np

try:
    import faiss  # type: ignore
    _HAS_FAISS = True
except Exception:  # pragma: no cover
    faiss = None; _HAS_FAISS = False

_SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")
def safe_id(x: str) -> str:
    if not _SAFE_ID.match(x or ""): raise ValueError("invalid identifier")
    return x

class VectorIndex:
    """ids[i] <-> row i. Backend chosen at construction."""
    def __init__(self, dim: int, backend: str = "auto", embedder_name: str = ""):
        self.dim, self.embedder_name = dim, embedder_name
        self.backend = "faiss" if (backend in ("auto", "faiss") and _HAS_FAISS) else "numpy"
        if backend == "faiss" and not _HAS_FAISS: raise RuntimeError("VECTOR_BACKEND=faiss but faiss is not installed")
        self.ids: List[str] = []
        self._mat = np.zeros((0, dim), dtype=np.float32)
        self._faiss = faiss.IndexFlatIP(dim) if self.backend == "faiss" else None
    def __len__(self) -> int: return len(self.ids)
    def add(self, ids: List[str], vectors: np.ndarray) -> None:
        if len(ids) != len(vectors): raise ValueError("ids/vectors length mismatch")
        if len(ids) == 0: return
        vectors = np.ascontiguousarray(vectors, dtype=np.float32)
        if vectors.shape[1] != self.dim: raise ValueError("dimension mismatch")
        self.ids.extend(ids)
        if self._faiss is not None: self._faiss.add(vectors)
        else: self._mat = np.vstack([self._mat, vectors])
    def search(self, qvec: np.ndarray, k: int) -> List[Tuple[str, float]]:
        if not self.ids: return []
        k = min(k, len(self.ids)); q = np.ascontiguousarray(qvec.reshape(1, -1), dtype=np.float32)
        if self._faiss is not None:
            sc, ix = self._faiss.search(q, k); pairs = [(int(i), float(s)) for i, s in zip(ix[0], sc[0]) if i >= 0]
        else:
            sc = (self._mat @ q[0]); order = np.argsort(-sc, kind="stable")[:k]; pairs = [(int(i), float(sc[i])) for i in order]
        return [(self.ids[i], s) for i, s in pairs]
    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        vecs = self._faiss.reconstruct_n(0, self._faiss.ntotal) if self._faiss is not None else self._mat
        np.save(directory / "vectors.npy", np.asarray(vecs, dtype=np.float32))
        (directory / "meta.json").write_text(json.dumps({"ids": self.ids, "dim": self.dim, "embedder": self.embedder_name}), encoding="utf-8")
    @classmethod
    def load(cls, directory: Path, backend: str = "auto") -> "VectorIndex":
        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        idx = cls(meta["dim"], backend, meta.get("embedder", ""))
        idx.add(meta["ids"], np.load(directory / "vectors.npy")); return idx
