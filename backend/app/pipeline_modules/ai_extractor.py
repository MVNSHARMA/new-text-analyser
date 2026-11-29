"""
ai_extractor.py - LLM extraction of the structured case record from an Indian legal document.

Changes from the earlier version:
  * the WHOLE document is read: semantic chunks are packed into windows (EXTRACT_WINDOW_CHARS, default 6000), each
    window goes to the LLM, and the results are merged deterministically (header facts: first non-empty value;
    outcome facts: last non-empty value; lists: ordered union). EXTRACTION_MODE=truncated restores the old
    head(6000)+tail(2000) behaviour for ablation. At most EXTRACT_MAX_WINDOWS (default 12) windows are sent;
    longer documents are sampled (first, last and evenly spaced windows) and this is reported in `_meta`.
  * a single configured model (GROQ_MODEL, optional GROQ_FALLBACK_MODELS); the model that answered is recorded.
"""
from __future__ import annotations
import logging, os
from typing import Any, Dict, List, Optional
from ..rag.chunker import Chunk, chunk_pages, group_for_extraction
from ..rag.config import get_settings
from ..rag.llm import LLM, GroqLLM, LLMUnavailable, parse_json_object

log = logging.getLogger("lexanalyze.extract")

EXTRACTION_PROMPT = """You are a legal document analyzer. Read the Indian legal document below and extract information.
Return ONLY a JSON object, nothing else, no explanation.
If a field is not present in the text, use "Not identified" (or an empty list). Do not guess.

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

_DEFAULT: Dict[str, Any] = {
    "judges": [], "lawyers": [], "complainant": "Not identified", "accused": "Not identified", "court": "Not identified",
    "case_number": "Not identified", "document_subtype": "Unknown", "what_happened": "Not available",
    "crime_or_issue": "Not identified", "sections_involved": [], "judgment": "Not available",
    "judgment_date": "Not identified", "judgment_outcome": "Unknown", "penalty_or_relief": "Not available",
}
_MISSING = {"", "not identified", "not available", "unknown", "none", "null", "n/a"}
_HEADER = ["complainant", "accused", "court", "case_number", "document_subtype", "what_happened", "crime_or_issue"]
_OUTCOME = ["judgment", "judgment_date", "judgment_outcome", "penalty_or_relief"]
_LISTS = ["judges", "lawyers", "sections_involved"]
_OUTCOME_LABELS = {"convicted", "acquitted", "bail granted", "bail rejected", "allowed", "dismissed", "directions issued", "unknown"}

def _missing(v: Any) -> bool:
    if v is None: return True
    if isinstance(v, list): return len(v) == 0
    return str(v).strip().lower() in _MISSING

def _fill(d: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(_DEFAULT)
    for k, dv in _DEFAULT.items():
        v = (d or {}).get(k)
        if isinstance(dv, list): out[k] = [str(x) for x in v if str(x).strip()] if isinstance(v, list) else []
        elif v is not None and str(v).strip(): out[k] = str(v).strip()
    if out["judgment_outcome"].lower() not in _OUTCOME_LABELS: out["judgment_outcome"] = "Unknown"
    return out

def merge_results(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(_DEFAULT)
    for k in _HEADER:
        for r in results:
            if not _missing(r.get(k)): out[k] = r[k]; break
    for k in _OUTCOME:
        for r in reversed(results):
            if not _missing(r.get(k)): out[k] = r[k]; break
    for k in _LISTS:
        seen, merged = set(), []
        for r in results:
            for x in r.get(k) or []:
                key = " ".join(str(x).lower().split())
                if key and key not in seen: seen.add(key); merged.append(str(x))
        out[k] = merged
    out["sections_involved"] = out["sections_involved"][:10]
    return out

def _select_windows(windows: List[str], cap: int) -> List[str]:
    if len(windows) <= cap: return windows
    head, tail = max(1, cap // 4), max(1, cap // 4)
    mid_n = cap - head - tail; mid = windows[head:len(windows) - tail]
    step = len(mid) / mid_n; picked = [mid[int(i * step)] for i in range(mid_n)]
    return windows[:head] + picked + windows[len(windows) - tail:]

def extract_with_ai(text: str, chunks: Optional[List[Chunk]] = None, llm: Optional[LLM] = None) -> Dict[str, Any]:
    s = get_settings(); llm = llm or GroqLLM(s)
    meta: Dict[str, Any] = {"mode": s.extraction_mode, "calls": 0, "chars_sent": 0, "models": [], "failed_windows": 0, "windows_skipped": 0}
    try:
        if s.extraction_mode == "truncated":
            windows = [text if len(text) <= 8000 else text[:6000] + "\n\n[...middle omitted...]\n\n" + text[-2000:]]
        else:
            chunks = chunks if chunks is not None else chunk_pages([text], s.chunk_target_chars, s.chunk_max_chars)
            windows = group_for_extraction(chunks, s.extract_window_chars) or [text]
            cap = int(os.environ.get("EXTRACT_MAX_WINDOWS", "12"))
            kept = _select_windows(windows, cap); meta["windows_skipped"] = len(windows) - len(kept); windows = kept
        results: List[Dict[str, Any]] = []
        for w in windows:
            try:
                r = llm.complete([{"role": "user", "content": EXTRACTION_PROMPT + w}], max_tokens=1500, temperature=0.0)
            except LLMUnavailable as exc:
                meta["failed_windows"] += 1; meta["error"] = str(exc); log.warning("extraction window failed: %s", exc); continue
            meta["calls"] += 1; meta["chars_sent"] += len(w)
            if r.model not in meta["models"]: meta["models"].append(r.model)
            parsed = parse_json_object(r.text)
            if parsed is None: meta["failed_windows"] += 1; continue
            results.append(_fill(parsed))
        meta["model_used"] = meta["models"][-1] if meta["models"] else None
        out = merge_results(results) if results else dict(_DEFAULT)
        out["_meta"] = meta
        return out
    except Exception as exc:  # noqa: BLE001
        log.error("extraction failed: %s: %s", type(exc).__name__, exc)
        out = dict(_DEFAULT); meta["error"] = f"{type(exc).__name__}: {exc}"; out["_meta"] = meta; return out
