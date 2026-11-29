"""
One-command check of your installation.   cd backend && python verify_setup.py [--pdf path/to/judgment.pdf]

Prints PASS / FAIL / SKIP for each component and exits with code 1 if anything FAILED. SKIP means "could not be
checked here" (e.g. no GROQ_API_KEY), which is NOT the same as working.
"""
from __future__ import annotations
import argparse, importlib, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from dotenv import load_dotenv; load_dotenv()
except Exception: pass

SAMPLE = [("IN THE HIGH COURT OF KERALA AT ERNAKULAM\n\nWRIT PETITION No. 4567 of 2025\n\nJUDGMENT\n\n1. The petitioner, Mr. A. Kumar, challenges the order dated 12.03.2025 passed by the District Collector rejecting his "
           "application for a licence. The learned counsel submitted that the order is arbitrary and violates Article 14 of the Constitution.\n\n"
           "2. Having heard the parties, this Court finds that the Collector did not give reasons. Accordingly, the writ petition is allowed and the impugned order is quashed. "
           "The respondent shall reconsider the application within four weeks.")]
results = []
def record(name, status, detail=""):
    results.append((name, status, detail)); print(f"[{status:4}] {name}" + (f" - {detail}" if detail else ""), flush=True)

def check(name):
    def deco(fn):
        try:
            out = fn()
            if out is None: record(name, "PASS")
            elif isinstance(out, tuple): record(name, out[0], out[1])
            else: record(name, "PASS", str(out))
        except Exception as exc:  # noqa: BLE001
            record(name, "FAIL", f"{type(exc).__name__}: {exc}")
        return fn
    return deco

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--pdf"); a = ap.parse_args()
    os.environ.setdefault("LEXANALYZE_DATA_DIR", tempfile.mkdtemp(prefix="lex_verify_"))

    @check("required packages")
    def _():
        def has(m):
            try: return importlib.util.find_spec(m) is not None
            except ValueError: return m in sys.modules
        missing = [m for m in ("fastapi", "pydantic", "pdfplumber", "pdf2image", "pytesseract", "sklearn", "numpy", "groq", "jose", "passlib", "slowapi") if not has(m)]
        if missing: raise RuntimeError("not installed: " + ", ".join(missing) + "  (pip install -r requirements.txt)")
    @check("tesseract / poppler (needed only for scanned PDFs)")
    def _():
        import shutil
        miss = [t for t in ("tesseract", "pdftoppm") if shutil.which(t) is None]
        return ("SKIP", "missing: " + ", ".join(miss) + " - scanned PDFs will fail; digital PDFs are fine") if miss else None
    from app.rag.config import get_settings
    from app.rag.embeddings import get_embedder
    s = get_settings()
    emb = {}
    @check("embedding backend")
    def _():
        emb["e"] = get_embedder(s.embedding_backend, s.embedding_model)
        if emb["e"].name.startswith("hashing"): return ("SKIP", f"using the lexical fallback '{emb['e'].name}' (NOT semantic). pip install -r requirements-rag.txt for sentence-transformers")
        return emb["e"].name
    @check("vector backend")
    def _():
        from app.rag.vector_store import _HAS_FAISS
        return "faiss" if (_HAS_FAISS and s.vector_backend in ("auto", "faiss")) else ("SKIP", "numpy index (faiss not installed; fine for small documents)")
    @check("metadata store")
    def _():
        from app.rag.metadata_store import MetadataStore
        st = MetadataStore(s); st.save_document("verify", "u", "f.pdf", 1, False, 0, "x"); st.delete_document("verify")
        return "postgresql" if st.pg else "sqlite"
    svc_holder = {}
    @check("chunk + embed + index + retrieve (no LLM)")
    def _():
        from app.rag.service import RagService
        svc = RagService(s, embedder=emb.get("e")); svc_holder["svc"] = svc
        info = svc.index_pages("verify-doc", SAMPLE, "sample.pdf", "verify-user")
        retr, by_id = svc._retriever("verify-doc"); top = retr.search("why was the order quashed", 1)[0]
        if "quashed" not in by_id[top.id].text.lower(): raise RuntimeError("retrieval returned the wrong passage")
        return f"{info['chunks']} chunk(s), embedder {info['embedder']}"
    key = os.environ.get("GROQ_API_KEY", "")
    @check("GROQ_API_KEY and model")
    def _():
        if not key: return ("SKIP", "GROQ_API_KEY not set - LLM features cannot be verified")
        from groq import Groq
        live = {m.id for m in Groq(api_key=key).models.list().data}
        wanted = [s.groq_model, *s.groq_fallback_models]; bad = [m for m in wanted if m not in live]
        if bad: raise RuntimeError(f"model id(s) not available on your key: {bad}. Run: python -m lexeval.check_models")
        return f"model '{s.groq_model}' is available"
    @check("LLM extraction (real call)")
    def _():
        if not key: return ("SKIP", "needs GROQ_API_KEY")
        from app.pipeline_modules.ai_extractor import extract_with_ai
        out = extract_with_ai(SAMPLE[0]); meta = out.pop("_meta")
        if meta.get("error") or "kerala" not in out["court"].lower(): raise RuntimeError(f"unexpected result: court={out['court']!r}, meta={meta}")
        return f"court={out['court']!r}, outcome={out['judgment_outcome']!r}, model={meta['model_used']}"
    @check("grounded Q&A (real call)")
    def _():
        if not key: return ("SKIP", "needs GROQ_API_KEY")
        r = svc_holder["svc"].ask("verify-doc", "What happened to the Collector's order?", "verify-user")
        if not r["answered"] or not r["citations"]: raise RuntimeError(f"no cited answer: {r}")
        return f"answered, grounded={r['grounded']}, cited pages={[c['page_start'] for c in r['citations']]}, model={r['model']}"
    if a.pdf:
        @check(f"end-to-end analyze_document on {a.pdf}")
        def _():
            from app.pipeline import analyze_document
            res = analyze_document(Path(a.pdf).read_bytes(), Path(a.pdf).name, user_id="verify-user")
            bad = [e for e in res["errors"] if "failed" in e.lower()]
            if bad: raise RuntimeError("; ".join(bad))
            if any(e.startswith("Extraction warning") for e in res["errors"]):
                if not key: return ("SKIP", f"{res['page_count']} pages, {res['chunk_count']} chunks, indexed={res['rag_indexed']}; LLM extraction NOT verified (no GROQ_API_KEY)")
                raise RuntimeError("LLM extraction failed: " + "; ".join(e for e in res["errors"] if e.startswith("Extraction warning")))
            return f"{res['page_count']} pages, {res['chunk_count']} chunks, indexed={res['rag_indexed']}, model={res['model_used'] or '(none)'}, ocr={res['used_ocr']}"
    print("\nSummary:", {k: sum(1 for _, st, _ in results if st == k) for k in ("PASS", "SKIP", "FAIL")})
    return 1 if any(st == "FAIL" for _, st, _ in results) else 0

if __name__ == "__main__":
    sys.exit(main())
