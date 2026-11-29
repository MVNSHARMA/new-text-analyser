"""
Metadata store for documents, chunks and Q&A logs.
SQLite (default, file in data_dir) or PostgreSQL when DATABASE_URL starts with postgres:// or postgresql://
(PostgreSQL support uses psycopg2 and has NOT been exercised in the development sandbox; test it before relying on it).
"""
from __future__ import annotations
import json, sqlite3, threading, time
from pathlib import Path
from typing import Any, Dict, List, Optional
from .chunker import Chunk
from .config import Settings, get_settings

_DDL = [
 """CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, user_id TEXT, filename TEXT, page_count INTEGER, used_ocr INTEGER,
    n_chunks INTEGER, embedder TEXT, created_at DOUBLE PRECISION, analysis_json TEXT)""",
 """CREATE TABLE IF NOT EXISTS chunks (doc_id TEXT, chunk_id TEXT, idx INTEGER, page_start INTEGER, page_end INTEGER, section TEXT,
    char_start INTEGER, char_end INTEGER, text TEXT, PRIMARY KEY (doc_id, chunk_id))""",
 "CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)",
 """CREATE TABLE IF NOT EXISTS qa_log (id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT, user_id TEXT, question TEXT, answer TEXT,
    grounded INTEGER, model TEXT, created_at DOUBLE PRECISION, citations_json TEXT)""",
]

class MetadataStore:
    def __init__(self, settings: Optional[Settings] = None):
        s = settings or get_settings(); self.url = s.database_url; self._lock = threading.Lock()
        self.pg = self.url.startswith(("postgres://", "postgresql://"))
        if self.pg:
            self._connect(); self._ph = "%s"
        else:
            path = Path(self.url.replace("sqlite:///", "")) if self.url.startswith("sqlite:///") else s.data_dir / "lexanalyze.db"
            path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(path), check_same_thread=False); self._ph = "?"
        for ddl in _DDL:
            if self.pg: ddl = ddl.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
            self._exec(ddl)
    def _connect(self) -> None:
        import psycopg2  # type: ignore
        self._conn = psycopg2.connect(self.url)

    def _exec(self, sql: str, params: tuple = ()) -> List[tuple]:
        sql = sql.replace("?", self._ph) if self.pg else sql
        with self._lock:
            for attempt in (1, 2):
                try:
                    cur = self._conn.cursor(); cur.execute(sql, params)
                    rows = cur.fetchall() if cur.description else []
                    self._conn.commit(); return rows
                except Exception as exc:  # noqa: BLE001
                    # PostgreSQL leaves the connection in an aborted state after any error: always roll back, and
                    # reconnect once if the server dropped an idle connection (common on hosted databases).
                    try: self._conn.rollback()
                    except Exception: pass
                    if self.pg and attempt == 1 and (getattr(self._conn, "closed", 0) or type(exc).__name__ in ("OperationalError", "InterfaceError")):
                        try: self._connect(); continue
                        except Exception: pass
                    raise
        return []
    def kv_get(self, key: str) -> Optional[str]:
        r = self._exec("SELECT v FROM kv WHERE k=?", (key,)); return r[0][0] if r else None
    def kv_set(self, key: str, value: str) -> None:
        self._exec("INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT (k) DO UPDATE SET v = excluded.v", (key, value))
    def save_document(self, doc_id: str, user_id: Optional[str], filename: str, page_count: int, used_ocr: bool,
                      n_chunks: int, embedder: str, analysis: Optional[Dict[str, Any]] = None) -> None:
        self._exec("DELETE FROM documents WHERE id=?", (doc_id,))
        self._exec("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?)",
                   (doc_id, user_id, filename, page_count, int(used_ocr), n_chunks, embedder, time.time(),
                    json.dumps(analysis) if analysis is not None else None))
    def save_chunks(self, doc_id: str, chunks: List[Chunk]) -> None:
        self._exec("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
        for c in chunks:
            self._exec("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?)",
                       (doc_id, c.chunk_id, c.idx, c.page_start, c.page_end, c.section, c.char_start, c.char_end, c.text))
    def get_document(self, doc_id: str) -> Optional[Dict[str, Any]]:
        r = self._exec("SELECT id,user_id,filename,page_count,used_ocr,n_chunks,embedder,created_at FROM documents WHERE id=?", (doc_id,))
        if not r: return None
        k = ("id", "user_id", "filename", "page_count", "used_ocr", "n_chunks", "embedder", "created_at")
        d = dict(zip(k, r[0])); d["used_ocr"] = bool(d["used_ocr"]); return d
    def get_chunks(self, doc_id: str) -> List[Chunk]:
        rows = self._exec("SELECT chunk_id,idx,page_start,page_end,section,char_start,char_end,text FROM chunks WHERE doc_id=? ORDER BY idx", (doc_id,))
        return [Chunk(r[0], r[1], r[7], r[5], r[6], r[2], r[3], r[4] or "") for r in rows]
    def list_documents(self, user_id: str) -> List[Dict[str, Any]]:
        rows = self._exec("SELECT id,filename,page_count,n_chunks,created_at FROM documents WHERE user_id=? ORDER BY created_at DESC", (user_id,))
        return [dict(zip(("id", "filename", "page_count", "n_chunks", "created_at"), r)) for r in rows]
    def delete_document(self, doc_id: str) -> None:
        for t, col in (("chunks", "doc_id"), ("qa_log", "doc_id"), ("documents", "id")):
            self._exec(f"DELETE FROM {t} WHERE {col}=?", (doc_id,))
    def log_qa(self, doc_id: str, user_id: Optional[str], question: str, result: Dict[str, Any]) -> None:
        self._exec("INSERT INTO qa_log (doc_id,user_id,question,answer,grounded,model,created_at,citations_json) VALUES (?,?,?,?,?,?,?,?)",
                   (doc_id, user_id, question, result.get("answer"), int(bool(result.get("grounded"))), result.get("model"),
                    time.time(), json.dumps(result.get("citations", []))))
    def qa_history(self, doc_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        rows = self._exec("SELECT question,answer,grounded,model,created_at FROM qa_log WHERE doc_id=? ORDER BY id DESC LIMIT ?", (doc_id, limit))
        return [dict(zip(("question", "answer", "grounded", "model", "created_at"), r)) for r in rows]
