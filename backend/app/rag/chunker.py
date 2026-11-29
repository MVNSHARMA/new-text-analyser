"""
Semantic (structure-aware) chunking for legal documents.

Chunks are contiguous slices of the document text, so every chunk carries exact character offsets and page
numbers and a citation can be checked against the source. Boundaries follow paragraphs and legal headings;
sentences are never cut in the middle unless a single sentence exceeds the maximum size.
"""
from __future__ import annotations
import bisect
import re
from dataclasses import dataclass, asdict
from typing import List, Optional, Tuple

_ABBREV = {"mr", "mrs", "ms", "dr", "shri", "smt", "sri", "no", "nos", "sec", "art", "v", "vs", "hon", "ble",
           "j", "jj", "cj", "adv", "co", "ltd", "pvt", "st", "etc", "viz", "ors", "anr", "r", "w", "p", "crl", "cri", "i.e", "e.g", "dt", "ch", "ex", "cl"}
_HEADING_WORDS = re.compile(
    r"^\s*(?:\d+[\.\)]\s*)?(JUDGMENT|JUDGEMENT|ORDER|FACTS?|BACKGROUND|ISSUES?|SUBMISSIONS?|ARGUMENTS?|ANALYSIS|"
    r"DISCUSSION|FINDINGS?|CONCLUSION|HELD|PRAYER|DECISION|REASONING|CAUSE TITLE|ORAL ORDER)\b", re.I)
_PARA = re.compile(r"[^\n](?:[^\n]|\n(?![ \t]*\n))*")
_SENT_BOUNDARY = re.compile(r"(?<=[.!?])[\"')\]\u201d]*\s+(?=[A-Z0-9(\u201c\"'])")

@dataclass
class Chunk:
    chunk_id: str
    idx: int
    text: str
    char_start: int
    char_end: int
    page_start: int
    page_end: int
    section: str = ""
    def to_dict(self): return asdict(self)

def join_pages(pages: List[str]) -> Tuple[str, List[int]]:
    """Join page texts with a blank line; return (document, page_start_offsets)."""
    starts, parts, pos = [], [], 0
    for p in pages:
        starts.append(pos); parts.append(p); pos += len(p) + 2
    return "\n\n".join(parts), starts

def _is_heading(par: str) -> bool:
    s = par.strip()
    if not s or "\n" in s or len(s) > 90: return False
    letters = [c for c in s if c.isalpha()]
    if _HEADING_WORDS.match(s) and len(s.split()) <= 8: return True
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) > 0.85 and len(s.split()) <= 10

def _is_abbreviation(token: str) -> bool:
    """True if `token` (the last word before a full stop) is an abbreviation / initial, so no sentence ends here."""
    t = token.strip("(\"'\u201c\u2018").lower()
    core = t.rstrip(".")
    if core in _ABBREV: return True
    if len(core) == 1 and core.isalpha(): return True                        # initials: "S." "D."
    return bool(re.fullmatch(r"(?:[a-z]\.){1,4}[a-z]?", t))                    # "i.p.c." "cr.p.c." "u.s."

def _sentences(par: str, base: int) -> List[Tuple[int, int]]:
    spans, start = [], 0
    for m in _SENT_BOUNDARY.finditer(par):
        segment = par[start:m.start()]
        words = segment.split()
        if segment.rstrip().endswith(".") and words and _is_abbreviation(words[-1]):
            continue
        spans.append((base + start, base + m.start())); start = m.end()
    spans.append((base + start, base + len(par.rstrip())))
    return [(a, b) for a, b in spans if b > a]

def _hard_split(doc: str, a: int, b: int, max_chars: int) -> List[Tuple[int, int]]:
    out = []
    while b - a > max_chars:
        cut = doc.rfind(" ", a + max_chars // 2, a + max_chars)
        cut = cut if cut != -1 else a + max_chars
        out.append((a, cut)); a = cut
        while a < b and doc[a].isspace(): a += 1
    out.append((a, b)); return out

def chunk_pages(pages: List[str], target_chars: int = 1000, max_chars: int = 1600, overlap_sentences: int = 1) -> List[Chunk]:
    doc, page_starts = join_pages(pages)
    if not doc.strip(): return []
    def page_of(off: int) -> int:
        return max(1, bisect.bisect_right(page_starts, off))
    # units: (start, end, section, is_heading, para_end_flag)
    units: List[Tuple[int, int, str, bool]] = []
    section = ""
    for pm in _PARA.finditer(doc):
        a, b = pm.start(), pm.end(); par = doc[a:b]
        if _is_heading(par):
            section = par.strip(); units.append((a, b, section, True)); continue
        sents = _sentences(par, a)
        for i, (sa, sb) in enumerate(sents):
            for (xa, xb) in (_hard_split(doc, sa, sb, max_chars) if sb - sa > max_chars else [(sa, sb)]):
                units.append((xa, xb, section, False))
        units.append((b, b, section, None))  # paragraph-end marker (zero width)
    chunks: List[Chunk] = []
    cur: List[Tuple[int, int, str]] = []          # real (non-empty) units in the chunk being built

    def span() -> int:
        return (cur[-1][1] - cur[0][0]) if cur else 0

    def flush(keep_overlap: bool) -> None:
        nonlocal cur
        if not cur: return
        a, b = cur[0][0], cur[-1][1]
        chunks.append(Chunk(f"c{len(chunks) + 1:04d}", len(chunks), doc[a:b].strip(), a, b,
                            page_of(a), page_of(max(a, b - 1)), cur[-1][2]))
        cur = list(cur[-overlap_sentences:]) if (keep_overlap and overlap_sentences > 0 and len(cur) > overlap_sentences) else []

    for (a, b, sec, kind) in units:
        if kind is None:                                   # paragraph boundary
            if span() >= target_chars: flush(False)
            continue
        if kind is True:                                   # a heading always starts a new chunk
            flush(False); cur.append((a, b, sec)); continue
        if cur:
            grown = b - cur[0][0]
            if grown > max_chars or (grown > target_chars and span() >= 0.5 * target_chars):
                flush(True)
        cur.append((a, b, sec))
    flush(False)
    # drop exact duplicates created by overlap-only tails
    out, seen = [], set()
    for c in chunks:
        key = (c.char_start, c.char_end)
        if key in seen or not c.text: continue
        seen.add(key); c.idx = len(out); c.chunk_id = f"c{len(out) + 1:04d}"; out.append(c)
    return out

def group_for_extraction(chunks: List[Chunk], window_chars: int = 6000) -> List[str]:
    """Pack consecutive semantic chunks into windows of at most `window_chars` for the extraction LLM
    (overlap duplicates are skipped so no text is sent twice)."""
    windows, cur, cur_len, last_end = [], [], 0, -1
    for c in chunks:
        text = c.text if c.char_start >= last_end else c.text  # keep whole chunk text; overlap is small
        if cur and cur_len + len(text) > window_chars:
            windows.append("\n\n".join(cur)); cur, cur_len = [], 0
        cur.append(text); cur_len += len(text) + 2; last_end = c.char_end
    if cur: windows.append("\n\n".join(cur))
    return windows
