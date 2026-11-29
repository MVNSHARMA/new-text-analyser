"""
Grounded question answering with verified citations.

Flow: retrieve top-k chunks -> ask the LLM to answer ONLY from numbered excerpts and cite them as [C1]..[Ck]
      -> verify the answer: every cited label must exist, every substantive sentence must be cited and lexically
      supported by its cited chunk (numbers must match exactly) -> return answer, citations and grounding flags.
Verification is a lexical check; it detects unsupported or mis-cited statements, it does not prove legal correctness.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence
from .chunker import Chunk
from .embeddings import content_tokens
from .llm import LLM, LLMUnavailable
from .retriever import Hit

DISCLAIMER = "This is decision support from the document text and is not legal advice."
INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
SYSTEM_PROMPT = (
    "You answer questions about ONE legal document using ONLY the numbered excerpts provided.\n"
    "Rules:\n"
    "1. Every sentence of your answer must end with the label(s) of the excerpt(s) that support it, e.g. [C2] or [C1][C3].\n"
    "2. Use only facts that appear in the excerpts. Do not use outside knowledge. Do not guess.\n"
    f"3. If the excerpts do not contain the answer, reply with exactly: {INSUFFICIENT}\n"
    "4. Use simple plain English, at most 150 words. Do not give legal advice."
)
_CITE = re.compile(r"\[(C\d+(?:\s*,\s*C\d+)*)\]")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\u2022\-])")

def _stem(t: str) -> str: return t[:5] if (len(t) > 5 and not any(c.isdigit() for c in t)) else t
def _has_digit(t: str) -> bool: return any(c.isdigit() for c in t)

def support_score(sentence: str, chunk_text: str) -> Dict[str, Any]:
    """Share of the sentence's content words found in the chunk; all numbers must appear exactly."""
    s_tok = content_tokens(sentence)
    if not s_tok: return {"coverage": 1.0, "numbers_ok": True}
    c_tok = content_tokens(chunk_text); c_set = {_stem(t) for t in c_tok}; c_exact = set(c_tok)
    nums = [t for t in s_tok if _has_digit(t)]
    numbers_ok = all(n in c_exact for n in nums)
    words = [t for t in s_tok if not _has_digit(t)]
    cov = (sum(_stem(t) in c_set for t in words) / len(words)) if words else 1.0
    return {"coverage": cov, "numbers_ok": numbers_ok}

def build_excerpts(hits: Sequence[Hit], chunks: Dict[str, Chunk]) -> tuple:
    labels: Dict[str, str] = {}; lines = []
    for n, h in enumerate(hits, 1):
        c = chunks[h.id]; lab = f"C{n}"; labels[lab] = h.id
        where = f"page {c.page_start}" if c.page_start == c.page_end else f"pages {c.page_start}-{c.page_end}"
        lines.append(f"[{lab}] ({where}{', ' + c.section[:50] if c.section else ''})\n{c.text}")
    return "\n\n".join(lines), labels

def verify_answer(answer: str, labels: Dict[str, str], chunks: Dict[str, Chunk],
                  min_coverage: float = 0.6) -> Dict[str, Any]:
    invalid, used = [], []
    def _fix(m: "re.Match") -> str:
        keep = []
        for lab in [x.strip() for x in m.group(1).split(",")]:
            if lab in labels:
                keep.append(lab)
                if lab not in used: used.append(lab)
            else: invalid.append(lab)
        return "".join(f"[{l}]" for l in keep)
    clean = _CITE.sub(_fix, answer)
    unsupported, checked = [], 0
    for sent in [s.strip() for s in _SENT.split(clean) if s.strip()]:
        cites = [lab for grp in _CITE.findall(sent) for lab in re.findall(r"C\d+", grp)]
        body = _CITE.sub("", sent).strip()
        if len(content_tokens(body)) < 3 or body.lower().startswith(("note:", "this is decision support")): continue
        checked += 1
        if not cites: unsupported.append({"sentence": body, "reason": "no citation"}); continue
        best = max((support_score(body, chunks[labels[l]].text) for l in cites), key=lambda r: (r["numbers_ok"], r["coverage"]))
        if not best["numbers_ok"]: unsupported.append({"sentence": body, "reason": "number not found in cited excerpt"})
        elif best["coverage"] < min_coverage: unsupported.append({"sentence": body, "reason": f"weak support (coverage {best['coverage']:.2f})"})
    return {"clean_answer": clean, "used_labels": used, "invalid_labels": invalid, "unsupported": unsupported,
            "sentences_checked": checked, "grounded": bool(used) and not unsupported and checked > 0}

def answer_question(question: str, hits: Sequence[Hit], chunks: Dict[str, Chunk], llm: LLM,
                    history: Optional[List[Dict[str, str]]] = None, max_tokens: int = 500) -> Dict[str, Any]:
    base = {"question": question, "disclaimer": DISCLAIMER}
    if not hits:
        return {**base, "answered": False, "answer": "I could not find anything relevant to this question in the document.",
                "citations": [], "grounded": False, "unsupported_sentences": [], "model": None}
    excerpts, labels = build_excerpts(hits, chunks)
    msgs: List[Dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for m in (history or [])[-4:]:
        if m.get("role") in ("user", "assistant") and m.get("content"): msgs.append({"role": m["role"], "content": m["content"][:800]})
    msgs.append({"role": "user", "content": f"EXCERPTS:\n{excerpts}\n\nQUESTION: {question}"})
    res = llm.complete(msgs, max_tokens=max_tokens, temperature=0.0)
    if res.text.strip().upper().startswith(INSUFFICIENT):
        return {**base, "answered": False, "answer": "The document does not appear to contain the answer to this question.",
                "citations": [], "grounded": False, "unsupported_sentences": [], "model": res.model}
    v = verify_answer(res.text, labels, chunks)
    cits = []
    for lab in v["used_labels"]:
        c = chunks[labels[lab]]; h = next(h for h in hits if h.id == labels[lab])
        cits.append({"label": lab, "chunk_id": c.chunk_id, "page_start": c.page_start, "page_end": c.page_end,
                     "section": c.section, "snippet": c.text[:400], "score": round(h.score, 4)})
    out = {**base, "answered": True, "answer": v["clean_answer"], "citations": cits, "grounded": v["grounded"],
           "unsupported_sentences": v["unsupported"], "invalid_citations": v["invalid_labels"], "model": res.model}
    if not v["grounded"]:
        out["warning"] = "Some statements could not be verified against the cited excerpts. Check the cited pages before relying on this answer."
    return out
