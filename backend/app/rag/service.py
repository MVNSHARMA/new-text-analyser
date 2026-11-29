"""RagService: index a document's pages (chunk -> embed -> vector index + metadata) and answer grounded questions."""
from __future__ import annotations
import logging, shutil
from collections import OrderedDict
from typing import Any, Dict, List, Optional
from .chunker import Chunk, chunk_pages
from .config import Settings, get_settings
from .embeddings import Embedder, content_tokens, get_embedder
from .llm import LLM, GroqLLM
from .metadata_store import MetadataStore
from .qa import answer_question
from .retriever import HybridRetriever
from .vector_store import VectorIndex, safe_id

log = logging.getLogger("lexanalyze.rag")

class NotFound(Exception): pass

class RagService:
    def __init__(self, settings: Optional[Settings] = None, embedder: Optional[Embedder] = None,
                 llm: Optional[LLM] = None, store: Optional[MetadataStore] = None):
        self.s = settings or get_settings()
        self._embedder, self._llm, self._store = embedder, llm, store
        self._cache: "OrderedDict[str, tuple]" = OrderedDict()
    @property
    def embedder(self) -> Embedder:
        if self._embedder is None: self._embedder = get_embedder(self.s.embedding_backend, self.s.embedding_model)
        return self._embedder
    @property
    def llm(self) -> LLM:
        if self._llm is None: self._llm = GroqLLM(self.s)
        return self._llm
    @property
    def store(self) -> MetadataStore:
        if self._store is None: self._store = MetadataStore(self.s)
        return self._store
    def _index_dir(self, doc_id: str):
        return self.s.data_dir / "indexes" / safe_id(doc_id)

    def index_pages(self, doc_id: str, pages: List[str], filename: str, user_id: Optional[str], used_ocr: bool = False,
                    analysis: Optional[Dict[str, Any]] = None, chunks: Optional[List[Chunk]] = None) -> Dict[str, Any]:
        safe_id(doc_id)
        chunks = chunks if chunks is not None else chunk_pages(pages, self.s.chunk_target_chars, self.s.chunk_max_chars)
        if not chunks: raise ValueError("no text to index")
        vecs = self.embedder.embed([c.text for c in chunks])
        idx = VectorIndex(self.embedder.dim, self.s.vector_backend, self.embedder.name)
        idx.add([c.chunk_id for c in chunks], vecs); idx.save(self._index_dir(doc_id))
        self.store.save_document(doc_id, user_id, filename, len(pages), used_ocr, len(chunks), self.embedder.name, analysis)
        self.store.save_chunks(doc_id, chunks)
        self._cache.pop(doc_id, None)
        return {"chunks": len(chunks), "embedder": self.embedder.name, "vector_backend": idx.backend}

    def _authorize(self, doc_id: str, user_id: Optional[str]) -> Dict[str, Any]:
        try: safe_id(doc_id)
        except ValueError: raise NotFound(doc_id)
        doc = self.store.get_document(doc_id)
        if doc is None or (doc.get("user_id") not in (None, user_id)): raise NotFound(doc_id)   # same error: no existence leak
        return doc

    def _retriever(self, doc_id: str):
        if doc_id in self._cache: self._cache.move_to_end(doc_id); return self._cache[doc_id]
        chunks = self.store.get_chunks(doc_id)
        if not chunks: raise NotFound(doc_id)
        try:
            index = VectorIndex.load(self._index_dir(doc_id), self.s.vector_backend)
            if index.embedder_name and index.embedder_name != self.embedder.name: raise ValueError("embedder changed")
        except (FileNotFoundError, ValueError, KeyError, OSError):
            # Index files missing (e.g. ephemeral disk after a restart) or built with another embedder: rebuild from the
            # chunks kept in the metadata store, so a persistent database alone is enough to keep documents queryable.
            log.info("rebuilding vector index for %s from stored chunks", doc_id)
            index = VectorIndex(self.embedder.dim, self.s.vector_backend, self.embedder.name)
            index.add([c.chunk_id for c in chunks], self.embedder.embed([c.text for c in chunks])); index.save(self._index_dir(doc_id))
        r = HybridRetriever([c.chunk_id for c in chunks], [c.text for c in chunks], self.embedder, index)
        self._cache[doc_id] = (r, {c.chunk_id: c for c in chunks})
        while len(self._cache) > 32: self._cache.popitem(last=False)
        return self._cache[doc_id]

    def ask(self, doc_id: str, question: str, user_id: Optional[str], top_k: Optional[int] = None,
            history: Optional[List[Dict[str, str]]] = None, mode: str = "hybrid") -> Dict[str, Any]:
        question = (question or "").strip()[:1000]
        if not question: raise ValueError("empty question")
        self._authorize(doc_id, user_id)
        retr, by_id = self._retriever(doc_id)
        k = max(1, min(int(top_k or self.s.top_k), 10))
        query = question
        if history and len(content_tokens(question)) < 2:        # short follow-up ("why?"): add the previous user question
            prev = [m["content"] for m in history if m.get("role") == "user"]
            if prev: query = prev[-1] + " " + question
        hits = [h for h in retr.search(query, k, mode) if h.dense >= self.s.min_dense_score or h.bm25 > 0]
        result = answer_question(question, hits, by_id, self.llm, history)
        result["retrieved"] = [{"chunk_id": h.id, "rank": h.rank, "score": round(h.score, 4), "dense": round(h.dense, 4), "bm25": round(h.bm25, 4)} for h in hits]
        result["retrieval_mode"] = mode
        try: self.store.log_qa(doc_id, user_id, question, result)
        except Exception as exc: log.warning("could not log QA: %s", exc)
        return result

    def get_chunks(self, doc_id: str, user_id: Optional[str]) -> List[Dict[str, Any]]:
        self._authorize(doc_id, user_id); return [c.to_dict() for c in self.store.get_chunks(doc_id)]
    def delete(self, doc_id: str, user_id: Optional[str]) -> None:
        self._authorize(doc_id, user_id); self.store.delete_document(doc_id)
        shutil.rmtree(self._index_dir(doc_id), ignore_errors=True); self._cache.pop(doc_id, None)
    def status(self) -> Dict[str, Any]:
        from .vector_store import _HAS_FAISS
        return {"embedder": self.embedder.name, "semantic_embeddings": self.embedder.name.startswith("st:"),
                "vector_backend": "faiss" if (_HAS_FAISS and self.s.vector_backend in ("auto", "faiss")) else "numpy",
                "database": "postgresql" if self.store.pg else "sqlite", "llm_model": self.s.groq_model,
                "extraction_mode": self.s.extraction_mode, "similarity_backend": self.s.similarity_backend}

_service: Optional[RagService] = None
def get_service() -> RagService:
    global _service
    if _service is None: _service = RagService()
    return _service
def set_service(svc: Optional[RagService]) -> None:
    global _service; _service = svc
