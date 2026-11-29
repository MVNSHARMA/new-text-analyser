# Architecture, what changed, and what is verified

## Pipeline (after this update)

```
PDF -> pdfplumber per page -> (whole document < 500 chars? -> Tesseract OCR per page)
    -> clean_pages (page numbers; running headers only if the same line is on >= 3 different pages)
    -> semantic chunking (paragraph/heading/sentence aware; exact char offsets + page numbers)
    -> LLM extraction over the WHOLE document (chunks packed into 6,000-char windows, merged deterministically)
       + regex fallback when the LLM returns all defaults
    -> index: embeddings -> vector index (FAISS or numpy) + chunks in the metadata store (SQLite or PostgreSQL)
    -> similar cases (hybrid dense+BM25; BM25 when only the lexical fallback embedder exists)

Chat:  question -> hybrid retrieval over the document's chunks -> LLM answers ONLY from numbered excerpts and cites [C1]..
       -> verification (cited labels exist; every sentence cited and lexically supported; numbers must match)
       -> answer + citations (page numbers, source text) + `grounded` flag + warning if something could not be verified
```

## Slides vs implementation

| Slide item | Status |
|---|---|
| Semantic chunking | Implemented (`app/rag/chunker.py`): paragraph/heading/sentence aware, legal abbreviations handled, exact offsets, page mapping |
| Sentence-transformer embeddings | Implemented, **optional** (`pip install -r requirements-rag.txt`). Without it a lexical hashing embedder is used; it is NOT semantic |
| FAISS vector store | Implemented, **optional**; numpy index is the fallback. ChromaDB is not implemented (the slide says "FAISS / ChromaDB"; one is enough) |
| PostgreSQL metadata store | Implemented via `DATABASE_URL`, **never run in development**; SQLite is the tested default. MongoDB is not implemented |
| RAG with grounded citations | Implemented. Citations are **chunk-level with page numbers** (a chunk is one or a few paragraphs), not paragraph numbers |
| ETL | Per-page extraction, OCR fallback, page-aware cleaning, chunking, indexing, metadata persistence |
| Knowledge graph | Not implemented |

## Other fixes in this update

* **Truncation fixed.** The old code sent only the first 6,000 + last 2,000 characters of long documents; the middle was never read. `EXTRACTION_MODE=truncated` still reproduces it for comparison. Very long documents (more than `EXTRACT_MAX_WINDOWS`, default 12, windows) are sampled (first, last and evenly spaced windows) and the response says so (`windows_skipped`).
* **One model, always recorded.** The hard-coded candidate list (including `qwen/qwen3.8-27b`, which could not be confirmed to exist) is gone. `GROQ_MODEL` (default `llama-3.3-70b-versatile`, which appears in Groq's published list) is used; `GROQ_FALLBACK_MODELS` is optional; every response carries `model_used`. Verify ids on your key with `python -m lexeval.check_models`.
* **No LLM key in the browser.** The frontend no longer calls Groq or reads `VITE_GROQ_API_KEY`. `/api/ai/*` and `/api/rag/*` now require login and are rate limited per user.
* **Authorization.** A document can only be queried by the user who uploaded it; other users get the same 404 as for a missing document.
* **Cleaning.** A line is removed as a running header/footer only if it appears on at least 3 different pages (the old rule removed any line repeated 3 times anywhere, including legitimate text).

## What has been verified, and how

Run in a sandbox with no internet: **53 automated tests pass** (chunker, embeddings, vector store, BM25/hybrid retrieval, answer verification, metadata store, service with authorization and persistence, extraction including a test that a fact in the middle of a long document is found in chunked mode and missed in truncated mode, page-aware cleaning, OCR of a generated scanned PDF with real Tesseract, full `analyze_document` on a real PDF, route handlers, the evaluation tools). Mutation checks confirmed that the key tests fail when the code is deliberately broken. The frontend type-checks with **no new errors** compared with the original.

**Not verified here (you must check on your machine, `python verify_setup.py`):**
* any call to the real Groq API (all LLM behaviour was tested with fakes), including prompt quality and whether the model follows the citation format;
* sentence-transformers and FAISS (not installable offline), so the quality of semantic retrieval is unmeasured;
* PostgreSQL;
* the FastAPI wiring itself (the app could not be started without `fastapi`; handlers were called directly, `main.py` was syntax-checked);
* a full `vite build` (the supplied `node_modules` lacks `react-router-dom`, `jspdf`, `docx`).

## Measured on the 60 team-written queries x 21-case corpus (small, team-written, not real case law)

| Method | Hit@1 | Hit@3 |
|---|---|---|
| TF-IDF + PIL boost (old) | 88.3% | 95.0% |
| TF-IDF without boost | 88.3% | 95.0% |
| BM25 | 91.7% | 95.0% |
| Hybrid dense+BM25 with the lexical fallback embedder | 83.3% | 95.0% |
| Dense only, lexical fallback embedder | 70.0% | 85.0% |

The differences between the top three are two or three queries and the confidence intervals overlap. With real sentence-transformer embeddings the hybrid has not been measured: run `python retrieval_recheck.py <queries_relevance.json>` after installing `requirements-rag.txt`.

## Known limits

* Verification of answers is lexical: it catches uncited, mis-cited and invented-number statements; it cannot prove legal correctness.
* A very long judgment is sampled, not fully read, once it exceeds `EXTRACT_MAX_WINDOWS` windows.
* The case-law corpus is still the 21-case hand-written sample; real "similar case" search needs a real judgment corpus.
* Free-tier hosting: the vector index lives on ephemeral disk (rebuilt from the database if `DATABASE_URL` is persistent); PyTorch does not fit small instances.
