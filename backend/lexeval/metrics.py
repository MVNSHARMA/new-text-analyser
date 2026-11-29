"""Field-level extraction metrics with bootstrap CIs, grounding (hallucination) check, length strata."""
from __future__ import annotations
import difflib, random, re
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

MISSING = {"", "not identified", "not available", "unknown", "none", "null", "n/a"}
HONORIFICS = r"\b(hon'?ble|honourable|justice|mr|mrs|ms|dr|shri|sri|smt|sh|j|cj|jj|adv|advocate|senior|learned|counsel|for|the)\b"
SCALAR_FIELDS = ["case_number", "case_number_strict", "court", "complainant", "accused", "judgment_outcome", "judgment_date"]
LIST_FIELDS = ["judges", "lawyers", "sections_involved"]
ALL_FIELDS = SCALAR_FIELDS + LIST_FIELDS
NAME_THRESH, SECTION_THRESH, COURT_THRESH = 0.85, 0.90, 0.85

def missing(v: Any) -> bool:
    if v is None: return True
    if isinstance(v, (list, tuple, set)): return len(v) == 0
    return str(v).strip().lower() in MISSING

def norm(s: Any) -> str:
    s = "" if s is None else str(s).lower().replace("'", "").replace("\u2019", "")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def norm_name(s: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(HONORIFICS, " ", norm(s))).strip()

def norm_section(s: Any) -> str:
    t = re.sub(r"\b(sections?|sec|s|under|of|the|act|code)\b", " ", norm(s))
    return " ".join(sorted(t.split()))

def ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()

def numbers(s: Any) -> Tuple[str, ...]:
    return tuple(re.findall(r"\d+", str(s or "")))

_DATE_FORMATS = ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%Y-%m-%d", "%d/%m/%y"]
def parse_date(s: Any) -> Optional[str]:
    t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", str(s or "").strip().replace(",", " "))
    t = re.sub(r"\s+", " ", t)
    for f in _DATE_FORMATS:
        try: return datetime.strptime(t, f).date().isoformat()
        except ValueError: pass
    return None

# ------------------------------------------------------------------ matching
def match_scalar(field: str, pred: Any, gold: Any) -> bool:
    if missing(pred): return False
    if field == "case_number":
        return numbers(pred) == numbers(gold) and len(numbers(gold)) > 0
    if field == "case_number_strict":
        return norm(pred) == norm(gold)
    if field == "court":
        return ratio(norm(pred), norm(gold)) >= COURT_THRESH
    if field in ("complainant", "accused"):
        return ratio(norm_name(pred), norm_name(gold)) >= NAME_THRESH
    if field == "judgment_outcome":
        return norm(pred) == norm(gold)
    if field == "judgment_date":
        a, b = parse_date(pred), parse_date(gold)
        return (a == b) if (a and b) else norm(pred) == norm(gold)
    raise KeyError(field)

def _item_sim(field: str, a: str, b: str) -> float:
    if field == "sections_involved":
        return 1.0 if ratio(norm_section(a), norm_section(b)) >= SECTION_THRESH else 0.0
    return 1.0 if ratio(norm_name(a), norm_name(b)) >= NAME_THRESH else 0.0

def match_list(field: str, pred: Sequence[str], gold: Sequence[str]) -> Tuple[int, int, int]:
    """Greedy one-to-one matching -> (tp, fp, fn)."""
    pred = [p for p in (pred or []) if not missing(p)]
    used, tp = set(), 0
    for g in gold or []:
        for i, p in enumerate(pred):
            if i not in used and _item_sim(field, p, g):
                used.add(i); tp += 1; break
    return tp, len(pred) - tp, len(gold or []) - tp

def prf(tp: int, fp: int, fn: int) -> Tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)

# ------------------------------------------------------------------ grounding (unsupported-output rate)
def is_grounded(field: str, value: str, text_norm: str, tokens: set) -> bool:
    if field in ("case_number", "sections_involved"):
        nums = numbers(value)
        return bool(nums) and all(n in tokens for n in nums)
    v = norm_name(value) if field in ("judges", "lawyers", "complainant", "accused") else norm(value)
    if not v: return True
    return v in text_norm or all(t in tokens for t in v.split())

GROUND_FIELDS = ["case_number", "court", "complainant", "accused", "judges", "lawyers", "sections_involved"]

def grounding(pred: Dict[str, Any], text: str) -> Tuple[int, int]:
    tn = norm(text); toks = set(tn.split())
    n = bad = 0
    for f in GROUND_FIELDS:
        v = pred.get(f)
        items = v if isinstance(v, list) else ([v] if not missing(v) else [])
        for it in items:
            if missing(it): continue
            n += 1
            if not is_grounded(f, str(it), tn, toks): bad += 1
    return n, bad

# ------------------------------------------------------------------ per-document scoring
def score_document(pred: Dict[str, Any], gold: Dict[str, Any], text: str, fields: Optional[set] = None):
    """Return (scores{field: 0/1 or F1 or None}, counts{list_field: (tp,fp,fn)}, (n_items, n_ungrounded))."""
    fields = fields or set(ALL_FIELDS)
    scores: Dict[str, Optional[float]] = {}
    counts: Dict[str, Tuple[int, int, int]] = {}
    for f in SCALAR_FIELDS:
        src = "case_number" if f == "case_number_strict" else f
        if f not in fields and src not in fields: scores[f] = None; continue
        g = gold.get(src)
        scores[f] = None if missing(g) else float(match_scalar(f, pred.get(src), g))
    for f in LIST_FIELDS:
        if f not in fields: scores[f] = None; continue
        g = gold.get(f) or []
        tp, fp, fn = match_list(f, pred.get(f) or [], g)
        counts[f] = (tp, fp, fn)
        scores[f] = prf(tp, fp, fn)[2] if g else None
    return scores, counts, grounding(pred, text)

# ------------------------------------------------------------------ aggregation
def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")

def boot_ci(xs: Sequence[float], n: int = 2000, seed: int = 0, alpha: float = 0.05) -> Tuple[float, float]:
    if not xs: return (float("nan"), float("nan"))
    rng = random.Random(seed); m = len(xs)
    means = sorted(mean([xs[rng.randrange(m)] for _ in range(m)]) for _ in range(n))
    return means[int(n * alpha / 2)], means[int(n * (1 - alpha / 2)) - 1]

def length_bin(n_chars: int) -> str:
    return "<=8k" if n_chars <= 8000 else ("8k-30k" if n_chars <= 30000 else ">30k")

def score_system(preds: Dict[str, Dict[str, Any]], gold: Dict[str, Dict[str, Any]],
                 texts: Dict[str, str], fields: Optional[set] = None) -> Dict[str, Any]:
    per_doc, doc_macro, strata = {}, {}, {}
    cnt = {f: [0, 0, 0] for f in LIST_FIELDS}
    gn = gbad = 0
    for d, g in gold.items():
        if d not in preds: continue
        sc, ct, (n, bad) = score_document(preds[d], g, texts.get(d, ""), fields)
        per_doc[d] = sc; gn += n; gbad += bad
        for f, (tp, fp, fn) in ct.items():
            for i, v in enumerate((tp, fp, fn)): cnt[f][i] += v
        vals = [v for v in sc.values() if v is not None]
        if vals: doc_macro[d] = mean(vals)
        strata.setdefault(length_bin(len(texts.get(d, ""))), []).append(d)
    out: Dict[str, Any] = {"fields": {}, "micro_lists": {}, "doc_macro": doc_macro}
    for f in ALL_FIELDS:
        xs = [s[f] for s in per_doc.values() if s.get(f) is not None]
        if xs: out["fields"][f] = {"n": len(xs), "mean": mean(xs), "ci": boot_ci(xs)}
    for f, (tp, fp, fn) in cnt.items():
        if tp + fp + fn: out["micro_lists"][f] = dict(zip(("precision", "recall", "f1"), prf(tp, fp, fn)), tp=tp, fp=fp, fn=fn)
    fm = [v["mean"] for v in out["fields"].values()]
    out["macro_mean"] = mean(fm)
    out["grounding"] = {"items": gn, "ungrounded": gbad, "unsupported_rate": gbad / gn if gn else float("nan")}
    out["by_length"] = {}
    for b, ds in strata.items():
        xs = [doc_macro[d] for d in ds if d in doc_macro]
        out["by_length"][b] = {"n_docs": len(ds), "macro_mean": mean(xs), "ci": boot_ci(xs)}
    return out

def paired_bootstrap(a: Dict[str, float], b: Dict[str, float], n: int = 5000, seed: int = 0) -> Dict[str, float]:
    """Paired bootstrap of mean(doc_macro_a - doc_macro_b) over shared docs; p ~ two-sided share of resamples crossing 0."""
    ids = sorted(set(a) & set(b)); diffs = [a[i] - b[i] for i in ids]
    if not diffs: return {"n": 0}
    rng = random.Random(seed); m = len(diffs)
    bs = [mean([diffs[rng.randrange(m)] for _ in range(m)]) for _ in range(n)]
    lo, hi = sorted(bs)[int(n * 0.025)], sorted(bs)[int(n * 0.975) - 1]
    p = 2 * min(sum(x <= 0 for x in bs), sum(x >= 0 for x in bs)) / n
    return {"n": m, "mean_diff": mean(diffs), "ci_lo": lo, "ci_hi": hi, "p_approx": min(1.0, p)}

# ------------------------------------------------------------------ OCR metrics
def _edit_distance(a: Sequence, b: Sequence) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]

def cer(hyp: str, ref: str) -> float:
    ref = re.sub(r"\s+", " ", ref).strip(); hyp = re.sub(r"\s+", " ", hyp).strip()
    return _edit_distance(hyp, ref) / max(1, len(ref))

def wer(hyp: str, ref: str) -> float:
    r, h = ref.split(), hyp.split()
    return _edit_distance(h, r) / max(1, len(r))
