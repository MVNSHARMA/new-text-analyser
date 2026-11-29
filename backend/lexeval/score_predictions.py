"""
Score a predictions file against VERIFIED ground truth, optionally compare two systems on the same documents.

  python -m lexeval.score_predictions --pred eval_data/old_predictions.json --gold eval_data/gold.json
  python -m lexeval.score_predictions --pred A.json --gold gold.json --compare B.json --names old,new

--pred/--compare accept (a) the output of lexeval.parse_exports, or (b) a lexeval run_extraction predictions file
(eval_out/predictions/<system>__<model>.json). Only documents present in BOTH the gold file and the predictions are scored.
Documents are grouped by source page count (<=2, 3-8, >8 pages) when the predictions carry `source_pages`.
With a small number of documents the confidence intervals are wide: read them, and report per-document results too.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from typing import Any, Dict

from . import metrics as M

def load(path: str) -> Dict[str, Dict[str, Any]]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return {k: v for k, v in d.items() if isinstance(v, dict) and not k.startswith(("EXAMPLE", "_"))}

def page_bin(p: Any) -> str:
    try: n = int(p)
    except (TypeError, ValueError): return "unknown"
    return "<=2 pages" if n <= 2 else ("3-8 pages" if n <= 8 else ">8 pages")

def score(pred: Dict[str, Dict[str, Any]], gold: Dict[str, Dict[str, Any]], fields=None):
    ids = sorted(set(pred) & set(gold))
    clean = {d: {k: v for k, v in pred[d].items() if k != "_meta"} for d in ids}
    return M.score_system(clean, {d: gold[d] for d in ids}, {d: "" for d in ids}, fields), ids

def fmt(x: float) -> str: return "-" if x != x else f"{x * 100:.1f}%"

def report(name: str, res: Dict[str, Any], ids, pred) -> str:
    L = [f"### {name}  (n = {len(ids)} documents)", "", "| Field | n | score | 95% CI |", "|---|---|---|---|"]
    for f in M.ALL_FIELDS:
        r = res["fields"].get(f)
        if r: L.append(f"| {f} | {r['n']} | {fmt(r['mean'])} | [{fmt(r['ci'][0])}, {fmt(r['ci'][1])}] |")
    L.append(f"| **macro mean over fields** | | {fmt(res['macro_mean'])} | |")
    bins: Dict[str, list] = {}
    for d in ids:
        if d in res["doc_macro"]: bins.setdefault(page_bin(pred[d].get("source_pages")), []).append(res["doc_macro"][d])
    if len(bins) > 1 or "unknown" not in bins:
        L += ["", "By source length (document-level macro score):", "", "| Length | n | mean | 95% CI |", "|---|---|---|---|"]
        for b in ("<=2 pages", "3-8 pages", ">8 pages", "unknown"):
            if b in bins: lo, hi = M.boot_ci(bins[b]); L.append(f"| {b} | {len(bins[b])} | {fmt(M.mean(bins[b]))} | [{fmt(lo)}, {fmt(hi)}] |")
    return "\n".join(L)

def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--pred", required=True); ap.add_argument("--gold", required=True)
    ap.add_argument("--compare"); ap.add_argument("--names", default="A,B"); ap.add_argument("--per-doc", action="store_true")
    a = ap.parse_args(); gold = load(a.gold); n1, n2 = (a.names.split(",") + ["B"])[:2]
    p1 = load(a.pred); r1, ids1 = score(p1, gold)
    if not ids1: sys.exit("no documents in common between predictions and gold (check the ids)")
    print(report(n1, r1, ids1, p1))
    if a.compare:
        p2 = load(a.compare); common = sorted(set(ids1) & set(p2))
        r1c, _ = score({d: p1[d] for d in common}, gold); r2, _ = score({d: p2[d] for d in common}, gold)
        print("\n" + report(n2, r2, common, p2))
        print(f"\nPaired bootstrap of the document-level macro score ({n2} minus {n1}) over {len(common)} shared documents:")
        pb = M.paired_bootstrap(r2["doc_macro"], r1c["doc_macro"]); print(json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in pb.items()}))
    if a.per_doc:
        print("\nPer document macro score:\n" + "\n".join(f"  {d}: {fmt(r1['doc_macro'].get(d, float('nan')))}" for d in ids1))

if __name__ == "__main__":
    main()
