"""
Extraction systems compared in the evaluation:
  regex          - the project's regex fallback only (rule-based baseline; covers 5 fields)
  llm_truncated  - the app's current behaviour: first 6000 + last 2000 chars -> one LLM call
  llm_chunked    - whole document in overlapping chunks -> one call per chunk -> deterministic merge
"""
from __future__ import annotations
import re
from typing import Any, Callable, Dict, List, Tuple

from .llm import complete, parse_json

# Identical to backend/app/pipeline_modules/ai_extractor.EXTRACTION_PROMPT (tests/test_prompt_sync.py checks this).
EXTRACTION_PROMPT = """You are a legal document analyzer. Read the Indian legal document below and extract information.
Return ONLY a JSON object, nothing else, no explanation.

Required JSON format:
{
  "judges": ["name1", "name2"],
  "lawyers": ["name1", "name2"],
  "complainant": "who filed the case",
  "accused": "who the case is against",
  "court": "court name",
  "case_number": "full case number",
  "document_subtype": "type of document",
  "what_happened": "3-4 sentences about the facts",
  "crime_or_issue": "main legal issue in 3-5 words",
  "sections_involved": ["Section X IPC", "Article Y"],
  "judgment": "what the court decided",
  "judgment_date": "date of judgment",
  "judgment_outcome": "one of: Convicted/Acquitted/Bail Granted/Bail Rejected/Allowed/Dismissed/Directions Issued/Unknown",
  "penalty_or_relief": "punishment or relief granted"
}

DOCUMENT:
"""

DEFAULT: Dict[str, Any] = {
    "judges": [], "lawyers": [], "complainant": "Not identified", "accused": "Not identified",
    "court": "Not identified", "case_number": "Not identified", "document_subtype": "Unknown",
    "what_happened": "Not available", "crime_or_issue": "Not identified", "sections_involved": [],
    "judgment": "Not available", "judgment_date": "Not identified", "judgment_outcome": "Unknown",
    "penalty_or_relief": "Not available",
}
MISSING = {"", "not identified", "not available", "unknown", "none", "null", "n/a"}
HEADER_SCALARS = ["complainant", "accused", "court", "case_number", "document_subtype", "what_happened", "crime_or_issue"]
OUTCOME_SCALARS = ["judgment", "judgment_date", "judgment_outcome", "penalty_or_relief"]
LIST_FIELDS = ["judges", "lawyers", "sections_involved"]

def is_missing(v: Any) -> bool:
    if v is None: return True
    if isinstance(v, list): return len(v) == 0
    return str(v).strip().lower() in MISSING

def fill_defaults(d: Dict[str, Any] | None) -> Dict[str, Any]:
    out = dict(DEFAULT)
    for k in DEFAULT:
        v = (d or {}).get(k)
        if isinstance(DEFAULT[k], list):
            out[k] = [str(x) for x in v] if isinstance(v, list) else []
        elif v is not None and str(v).strip():
            out[k] = str(v).strip()
    out["sections_involved"] = out["sections_involved"][:10]  # same cap as the app
    return out

# ---------------------------------------------------------------- baselines / systems
def regex_only(text: str, **_) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    from app.pipeline import _regex_fallback  # the project's own rule-based extractor
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        fb = _regex_fallback(text)
    return fill_defaults(fb), {"n_chars_sent": 0, "calls": 0, "model_reported": None, "latency_s": 0.0}

def _one_call(text: str, model: str) -> Tuple[Dict[str, Any] | None, str, float]:
    raw, reported, lat = complete(EXTRACTION_PROMPT + text, model)
    return parse_json(raw), reported, lat

def llm_truncated(text: str, model: str, **_) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    sent = text if len(text) <= 8000 else text[:6000] + "\n\n[...middle omitted...]\n\n" + text[-2000:]
    d, reported, lat = _one_call(sent, model)
    meta = {"n_chars_sent": len(sent), "calls": 1, "model_reported": reported, "latency_s": lat,
            "parse_failed": d is None}
    return fill_defaults(d), meta

def split_chunks(text: str, size: int = 6000, overlap: int = 500) -> List[str]:
    if len(text) <= size:
        return [text]
    chunks, i = [], 0
    while i < len(text):
        j = min(len(text), i + size)
        if j < len(text):  # prefer to break at a paragraph/line boundary
            k = text.rfind("\n", i + size // 2, j)
            j = k if k != -1 else j
        chunks.append(text[i:j])
        if j >= len(text): break
        i = max(j - overlap, i + 1)
    return chunks

def merge_chunk_results(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Deterministic merge. Header facts: first non-missing (chunk order). Outcome facts: LAST non-missing.
    Lists: ordered union (case-insensitive), capped at 10 sections like the app."""
    out = dict(DEFAULT)
    for k in HEADER_SCALARS:
        for r in results:
            if not is_missing(r.get(k)): out[k] = r[k]; break
    for k in OUTCOME_SCALARS:
        for r in reversed(results):
            if not is_missing(r.get(k)): out[k] = r[k]; break
    for k in LIST_FIELDS:
        seen, merged = set(), []
        for r in results:
            for x in r.get(k) or []:
                key = re.sub(r"\s+", " ", str(x).lower()).strip()
                if key and key not in seen: seen.add(key); merged.append(str(x))
        out[k] = merged
    out["sections_involved"] = out["sections_involved"][:10]
    return out

def llm_chunked(text: str, model: str, chunk_chars: int = 6000, overlap: int = 500, **_):
    chunks = split_chunks(text, chunk_chars, overlap)
    results, lat, reported, failed = [], 0.0, None, 0
    for c in chunks:
        d, reported, l = _one_call(c, model)
        lat += l
        if d is None: failed += 1; continue
        results.append(fill_defaults(d))
    merged = merge_chunk_results(results) if results else dict(DEFAULT)
    return merged, {"n_chars_sent": sum(map(len, chunks)), "calls": len(chunks), "model_reported": reported,
                    "latency_s": lat, "chunks_failed": failed}

def llm_semantic(text: str, model: str, window_chars: int = 6000, **_):
    """The NEW pipeline's extraction: semantic chunks packed into windows (app.rag.chunker), one call per window, deterministic merge."""
    from app.rag.chunker import chunk_pages, group_for_extraction
    windows = group_for_extraction(chunk_pages([text]), window_chars) or [text]
    results, lat, reported, failed = [], 0.0, None, 0
    for w in windows:
        d, reported, l = _one_call(w, model); lat += l
        if d is None: failed += 1; continue
        results.append(fill_defaults(d))
    merged = merge_chunk_results(results) if results else dict(DEFAULT)
    return merged, {"n_chars_sent": sum(map(len, windows)), "calls": len(windows), "model_reported": reported, "latency_s": lat, "chunks_failed": failed}

SYSTEMS: Dict[str, Callable] = {"regex": regex_only, "llm_truncated": llm_truncated, "llm_chunked": llm_chunked, "llm_semantic": llm_semantic}
SUPPORTED_FIELDS = {"regex": {"case_number", "court", "complainant", "accused"}}  # others: all fields


# ---- Added after the first dev run: keep every chunk's answer so merge rules can be compared WITHOUT new API calls.
# ---- llm_chunked below replaces the earlier definition; the only difference is that it also stores "chunk_results".
def merge_chunk_results_v2(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Same as merge_chunk_results, except judgment_date = the FIRST chunk whose date is complete and parseable
    (day, month and year). Chunks often return partial dates ('2025-02-??', '2024') or dates of other events."""
    from .metrics import parse_date
    out = merge_chunk_results(results)
    for r in results:
        if not is_missing(r.get("judgment_date")) and parse_date(r["judgment_date"]):
            out["judgment_date"] = r["judgment_date"]
            break
    return out

def _chunked(text: str, model: str, merge, chunk_chars: int = 6000, overlap: int = 500):
    chunks = split_chunks(text, chunk_chars, overlap)
    results, lat, reported, failed = [], 0.0, None, 0
    for c in chunks:
        d, reported, l = _one_call(c, model)
        lat += l
        if d is None: failed += 1; continue
        results.append(fill_defaults(d))
    merged = merge(results) if results else dict(DEFAULT)
    return merged, {"n_chars_sent": sum(map(len, chunks)), "calls": len(chunks), "model_reported": reported,
                    "latency_s": lat, "chunks_failed": failed, "chunk_results": results}

def llm_chunked(text: str, model: str, chunk_chars: int = 6000, overlap: int = 500, **_):
    return _chunked(text, model, merge_chunk_results, chunk_chars, overlap)

def llm_chunked_v2(text: str, model: str, chunk_chars: int = 6000, overlap: int = 500, **_):
    return _chunked(text, model, merge_chunk_results_v2, chunk_chars, overlap)

SYSTEMS["llm_chunked"] = llm_chunked
SYSTEMS["llm_chunked_v2"] = llm_chunked_v2


# ---- Added for the test run: every model answer is saved on disk, so a stop or a rate limit never wastes finished work.
# ---- This definition replaces the earlier _one_call; the answers themselves are unchanged.
import hashlib as _hashlib, json as _json, os as _os
from pathlib import Path as _Path
from . import llm as _llm

def _one_call(text: str, model: str):
    prompt = EXTRACTION_PROMPT + text
    sig = "|".join([model, _os.environ.get("LEXEVAL_MAX_TOKENS", "1500"), _os.environ.get("LEXEVAL_REASONING_EFFORT", ""), prompt])
    cdir = _Path(_os.environ.get("LEXEVAL_CACHE", "eval_cache")) / "calls"
    cdir.mkdir(parents=True, exist_ok=True)
    f = cdir / (_hashlib.sha256(sig.encode("utf-8")).hexdigest() + ".json")
    if f.exists():
        c = _json.loads(f.read_text(encoding="utf-8"))
        return c["parsed"], c["reported"], 0.0
    raw, reported, lat = complete(prompt, model)
    parsed = parse_json(raw)
    if _llm.LAST.get("finish_reason") != "length":     # never save an answer that was cut off
        f.write_text(_json.dumps({"parsed": parsed, "reported": reported, "raw": raw,
                                  "finish_reason": _llm.LAST.get("finish_reason")}, ensure_ascii=False), encoding="utf-8")
    return parsed, reported, lat
