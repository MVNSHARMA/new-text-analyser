"""Analysis of stored predictions (no model calls).

  python -m lexeval.analysis eval_out_test eval_data/gold_test.json openai/gpt-oss-120b --docs eval_data/docs

Writes  <out>/analysis__<model>.md,  <out>/analysis__<model>.json  and  <out>/errors__<model>.csv.

Contents
  1  per-field table (recomputed; must equal the toolkit's results table)
  2  four-field common mean (case number, court, complainant, accused) with paired bootstrap differences
  3  paired differences S3' - S2 per field
  4  length strata
  5  pre-specified secondary analyses: (i) swapped parties, (ii) Allowed = Directions Issued, (iii) bracketed text removed
  6  exploratory: outcome confusion matrices and majority-class baseline, date failure types
  7  cost: calls, tokens, windows per document
"""
from __future__ import annotations
import argparse, csv, json, re, tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from . import metrics as M
from .extractors import SUPPORTED_FIELDS
from .run_extraction import load_text

SYSTEMS = ["regex", "llm_truncated", "llm_chunked", "llm_chunked_v2"]
NAME = {"regex": "S1 regex", "llm_truncated": "S2 truncated", "llm_chunked": "S3 chunked", "llm_chunked_v2": "S3' chunked + date rule"}
FOUR = ["case_number", "court", "complainant", "accused"]
NINE = ["case_number", "court", "complainant", "accused", "judgment_outcome", "judgment_date", "judges", "lawyers", "sections_involved"]
BRACKETS = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")

def f3(x): return "n/a" if x is None or x != x else f"{x:.3f}"
def ci(xs): lo, hi = M.boot_ci(xs); return f"[{lo:.3f}, {hi:.3f}]"
def pd(r): return "n/a" if r.get("n", 0) == 0 else f"{r['mean_diff']:+.3f} [{r['ci_lo']:+.3f}, {r['ci_hi']:+.3f}]"

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("gold"); ap.add_argument("model")
    ap.add_argument("--docs", default="eval_data/docs")
    a = ap.parse_args()
    out, tag = Path(a.out), a.model.replace("/", "_")
    gold = json.load(open(a.gold))
    preds, cleaned = {}, {}
    for s in SYSTEMS:
        f = out / "predictions" / f"{s}__{tag}.json"
        if f.exists():
            preds[s] = json.load(open(f))
            cleaned[s] = {d: {k: v for k, v in p.items() if k != "_meta"} for d, p in preds[s].items() if "error" not in p.get("_meta", {})}
    systems = [s for s in SYSTEMS if s in preds]
    docs = sorted(d for d in gold if all(d in cleaned[s] for s in systems))
    cache = Path(tempfile.mkdtemp())
    texts = {d: load_text(Path(a.docs) / f"{d}.pdf", cache) for d in docs}
    G = {d: gold[d] for d in docs}

    # per-document scores
    sc: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for s in systems:
        sc[s] = {d: M.score_document(cleaned[s][d], G[d], texts[d], SUPPORTED_FIELDS.get(s))[0] for d in docs}
    res = {s: M.score_system({d: cleaned[s][d] for d in docs}, G, texts, SUPPORTED_FIELDS.get(s)) for s in systems}
    J: Dict[str, Any] = {"n_docs": len(docs), "systems": systems}
    L: List[str] = [f"# Analysis of stored predictions (model `{a.model}`, {len(docs)} documents)\n"]

    # 1 per-field table
    L += ["## 1. Per-field results (mean [95% bootstrap CI]; lists: document-level F1)\n", "| Field | " + " | ".join(NAME[s] for s in systems) + " |", "|---|" + "---|" * len(systems)]
    for f in M.ALL_FIELDS:
        row = []
        for s in systems:
            r = res[s]["fields"].get(f)
            row.append("n/a" if not r else f"{r['mean']:.3f} [{r['ci'][0]:.3f}, {r['ci'][1]:.3f}] (n={r['n']})")
        L.append(f"| {f} | " + " | ".join(row) + " |")
    L.append("| macro mean (toolkit, ten rows) | " + " | ".join(f3(res[s]["macro_mean"]) for s in systems) + " |")
    nine = {s: M.mean([res[s]["fields"][f]["mean"] for f in NINE if f in res[s]["fields"]]) for s in systems}
    L.append("| mean of the nine annotated fields (each once) | " + " | ".join(f3(nine[s]) if s != "regex" else "n/a" for s in systems) + " |")
    L.append("\nUnsupported-output rate: " + "; ".join(f"{NAME[s]} {res[s]['grounding']['unsupported_rate']:.3f} ({res[s]['grounding']['ungrounded']}/{res[s]['grounding']['items']})" for s in systems) + "\n")
    J["fields"] = {s: res[s]["fields"] for s in systems}; J["unsupported"] = {s: res[s]["grounding"] for s in systems}
    L += ["Unsupported items by field (flagged / checked), and a rate that leaves out two known false-alarm classes found after the test run (court names that are not literally in the text, and provision numbers with a letter or sub-clause such as 498A or 371F(n)); this adjustment is exploratory:\n", "| System | " + " | ".join(M.GROUND_FIELDS) + " | flagged | adjusted flagged | rate (adjusted) |", "|---|" + "---|" * (len(M.GROUND_FIELDS) + 3)]
    J["unsupported_by_field"] = {}
    for s in systems:
        flagged, checked, adj = Counter(), Counter(), 0
        for d in docs:
            tn = M.norm(texts[d]); toks = set(tn.split())
            for f in M.GROUND_FIELDS:
                v = cleaned[s][d].get(f); items = v if isinstance(v, list) else ([v] if not M.missing(v) else [])
                for it in items:
                    if M.missing(it): continue
                    checked[f] += 1
                    if not M.is_grounded(f, str(it), tn, toks):
                        flagged[f] += 1
                        if not (f == "court" or (f == "sections_involved" and re.search(r"\d+[A-Za-z]\b|\d+\([a-z]\)", str(it)))): adj += 1
        tot_c, tot_f = sum(checked.values()), sum(flagged.values())
        J["unsupported_by_field"][s] = {"flagged": dict(flagged), "checked": dict(checked), "adjusted_flagged": adj, "adjusted_rate": adj / tot_c if tot_c else None}
        L.append(f"| {NAME[s]} | " + " | ".join(f"{flagged[f]}/{checked[f]}" for f in M.GROUND_FIELDS) + f" | {tot_f}/{tot_c} | {adj} | {adj / tot_c:.3f} |")
    L.append("")

    # 2 four-field common mean
    four = {s: {d: M.mean([sc[s][d][f] for f in FOUR if sc[s][d].get(f) is not None]) for d in docs} for s in systems}
    L += ["## 2. Four-field common mean (case number, court, complainant, accused)\n", "| System | Mean [95% CI] |", "|---|---|"]
    for s in systems: L.append(f"| {NAME[s]} | {M.mean(list(four[s].values())):.3f} {ci(list(four[s].values()))} |")
    L.append("\nPaired differences (mean over documents, 95% bootstrap CI):\n")
    pairs = [("llm_truncated", "regex"), ("llm_chunked", "regex"), ("llm_chunked_v2", "regex"), ("llm_chunked", "llm_truncated"), ("llm_chunked_v2", "llm_truncated"), ("llm_chunked_v2", "llm_chunked")]
    J["four_field_diffs"] = {}
    for x, y in pairs:
        if x in four and y in four:
            r = M.paired_bootstrap(four[x], four[y]); J["four_field_diffs"][f"{x}-{y}"] = r
            L.append(f"- {NAME[x]} minus {NAME[y]}: {pd(r)}")
    L.append("")

    nine_doc = {s: {d: M.mean([sc[s][d][f] for f in NINE if sc[s][d].get(f) is not None]) for d in docs} for s in systems if s != "regex"}
    L += ["Nine annotated fields (each once; LLM systems only), mean [95% CI]: " + "; ".join(f"{NAME[s]} {M.mean(list(nine_doc[s].values())):.3f} {ci(list(nine_doc[s].values()))}" for s in nine_doc)]
    J["nine_field_diffs"] = {}
    for x, y in (("llm_chunked", "llm_truncated"), ("llm_chunked_v2", "llm_truncated"), ("llm_chunked_v2", "llm_chunked")):
        if x in nine_doc and y in nine_doc:
            r = M.paired_bootstrap(nine_doc[x], nine_doc[y]); J["nine_field_diffs"][f"{x}-{y}"] = r
            L.append(f"- nine-field mean, {NAME[x]} minus {NAME[y]}: {pd(r)}")
    L.append("")

    # 3 per-field paired differences S3' - S2
    if "llm_chunked_v2" in sc and "llm_truncated" in sc:
        L += ["## 3. Per-field paired differences, S3' minus S2 (exploratory: ten fields, no multiplicity correction)\n", "| Field | Difference [95% CI] |", "|---|---|"]
        J["field_diffs"] = {}
        for f in M.ALL_FIELDS:
            xa = {d: sc["llm_chunked_v2"][d][f] for d in docs if sc["llm_chunked_v2"][d].get(f) is not None}
            xb = {d: sc["llm_truncated"][d][f] for d in docs if sc["llm_truncated"][d].get(f) is not None}
            r = M.paired_bootstrap(xa, xb); J["field_diffs"][f] = r; L.append(f"| {f} | {pd(r)} |")
        L.append("")

    # 4 length strata
    L += ["## 4. By document length (characters of cleaned text)\n", "| Stratum | n | " + " | ".join(f"{NAME[s]}: four-field / macro(10)" for s in systems) + " |", "|---|---|" + "---|" * len(systems)]
    bins: Dict[str, List[str]] = {}
    for d in docs: bins.setdefault(M.length_bin(len(texts[d])), []).append(d)
    J["by_length"] = {}
    for b in ("<=8k", "8k-30k", ">30k"):
        ds = bins.get(b, [])
        if not ds: continue
        cells = []
        for s in systems:
            fm = M.mean([four[s][d] for d in ds]); mm = M.mean([res[s]["doc_macro"][d] for d in ds if d in res[s]["doc_macro"]])
            cells.append(f"{fm:.3f} / {mm:.3f}"); J["by_length"].setdefault(b, {})[s] = {"four_field": fm, "macro10": mm, "n": len(ds)}
        L.append(f"| {b} | {len(ds)} | " + " | ".join(cells) + " |")
    if "llm_truncated" in sc and "llm_chunked_v2" in sc:
        L.append("\nLawyers F1 by stratum (S2 / S3'): " + "; ".join(f"{b} {M.mean([sc['llm_truncated'][d]['lawyers'] for d in ds]):.3f} / {M.mean([sc['llm_chunked_v2'][d]['lawyers'] for d in ds]):.3f}" for b, ds in bins.items()))
    L.append("")

    # 5 secondary analyses
    L += ["## 5. Pre-specified secondary analyses (reported next to, never instead of, the primary scores)\n"]
    llm = [s for s in systems if s != "regex"]
    L += ["**(i) Party fields also accept the other party of the gold annotation; (iii) bracketed text removed from predicted names**\n", "| System | Field | Primary | (i) swapped | (iii) no brackets | (i)+(iii) |", "|---|---|---|---|---|---|"]
    J["secondary"] = {}
    for s in systems:
        for f, other in (("complainant", "accused"), ("accused", "complainant")):
            prim, sw, nb, both = [], [], [], []
            for d in docs:
                g, o = G[d].get(f), G[d].get(other)
                if M.missing(g): continue
                p = cleaned[s][d].get(f); pb = BRACKETS.sub("", p) if isinstance(p, str) else p
                ok = M.match_scalar(f, p, g); okb = M.match_scalar(f, pb, g)
                sw_ok = ok or (not M.missing(o) and M.match_scalar(f, p, o)); both_ok = okb or (not M.missing(o) and M.match_scalar(f, pb, o))
                prim.append(float(ok)); sw.append(float(sw_ok)); nb.append(float(okb)); both.append(float(both_ok))
            J["secondary"][f"{s}:{f}"] = {"primary": M.mean(prim), "swap": M.mean(sw), "nobrackets": M.mean(nb), "both": M.mean(both), "n": len(prim)}
            L.append(f"| {NAME[s]} | {f} | {M.mean(prim):.3f} | {M.mean(sw):.3f} | {M.mean(nb):.3f} | {M.mean(both):.3f} |")
    L.append("")
    L += ["**(ii) Outcome with Allowed and Directions Issued merged**\n", "| System | Primary accuracy | Merged accuracy | Merged accuracy [95% CI] |", "|---|---|---|---|"]
    mg = lambda v: "allowed" if M.norm(v) in ("allowed", "directions issued") else M.norm(v)
    outc = [d for d in docs if not M.missing(G[d].get("judgment_outcome"))]
    for s in llm:
        prim = [float(M.match_scalar("judgment_outcome", cleaned[s][d].get("judgment_outcome"), G[d]["judgment_outcome"])) for d in outc]
        mer = [float(mg(cleaned[s][d].get("judgment_outcome")) == mg(G[d]["judgment_outcome"])) for d in outc]
        J["secondary"][f"{s}:outcome_merged"] = {"primary": M.mean(prim), "merged": M.mean(mer), "n": len(outc)}
        L.append(f"| {NAME[s]} | {M.mean(prim):.3f} | {M.mean(mer):.3f} | {ci(mer)} |")
    L.append("")

    # 6 exploratory
    L += ["## 6. Exploratory (post hoc, after the test run): outcome and date\n"]
    gc = Counter(M.norm(G[d]["judgment_outcome"]) for d in outc); maj, k = gc.most_common(1)[0]
    L.append(f"Gold outcome counts: {dict(gc)}. Always predicting the majority label (\"{maj}\") would score {k}/{len(outc)} = {k/len(outc):.3f}.\n")
    J["outcome_majority"] = {"label": maj, "share": k / len(outc)}
    for s in ("llm_truncated", "llm_chunked", "llm_chunked_v2"):
        if s not in cleaned: continue
        cm = Counter((M.norm(G[d]["judgment_outcome"]), M.norm(cleaned[s][d].get("judgment_outcome")) or "(empty)") for d in outc)
        L.append(f"Outcome confusion, {NAME[s]} (gold -> predicted: count): " + "; ".join(f"{g} -> {p}: {n}" for (g, p), n in sorted(cm.items(), key=lambda x: -x[1])) + "\n")
    c_merged = Counter("allowed" if M.norm(G[d]["judgment_outcome"]) in ("allowed", "directions issued") else M.norm(G[d]["judgment_outcome"]) for d in outc)
    L.append(f"With Allowed and Directions Issued merged, always predicting \"{c_merged.most_common(1)[0][0]}\" would score {c_merged.most_common(1)[0][1]}/{len(outc)} = {c_merged.most_common(1)[0][1]/len(outc):.3f}.\n")
    J["outcome_majority_merged"] = c_merged.most_common(1)[0][1] / len(outc)
    if "llm_truncated" in sc:
        off = {}
        for d in docs:
            m_ = re.search(r"Appearances\s+for\s+Parties", texts[d]); off[d] = m_.start() if m_ else None
        late = [d for d in docs if off[d] is not None and off[d] > 6000]; early = [d for d in docs if off[d] is not None and off[d] <= 6000]
        if late:
            fl = lambda ds, s_: M.mean([sc[s_][d]["lawyers"] for d in ds]) if ds else float("nan")
            offs = sorted(off[d] for d in late)
            L.append(f"Counsel list (\"Appearances for Parties\") begins after character 6,000 in {len(late)} of {len(docs)} documents (offsets {offs[0]:,} to {offs[-1]:,}, median {offs[len(offs)//2]:,}). Lawyers F1, S2: {fl(late,'llm_truncated'):.3f} on those documents and {fl(early,'llm_truncated'):.3f} on the others"
                     + (f"; S3': {fl(late,'llm_chunked_v2'):.3f} and {fl(early,'llm_chunked_v2'):.3f}." if "llm_chunked_v2" in sc else ".") + "\n")
            J["counsel_late"] = {"n_late": len(late), "offsets": [offs[0], offs[len(offs)//2], offs[-1]], "s2_late": fl(late, "llm_truncated"), "s2_early": fl(early, "llm_truncated")}
    for s_ in ("llm_truncated", "llm_chunked_v2"):
        if s_ in cleaned:
            nj = sum(1 for d in docs if any(M.match_list("judges", cleaned[s_][d].get("judges") or [], G[d]["judges"])[1:]))
            L.append(f"Documents with at least one extra or missing judge, {NAME[s_]}: {nj} of {len(docs)}.")
    L.append("")
    L += ["| System | Date correct | Complete but wrong | Incomplete or unparseable |", "|---|---|---|---|"]
    J["date_types"] = {}
    for s in ("llm_truncated", "llm_chunked", "llm_chunked_v2"):
        if s not in cleaned: continue
        c = Counter()
        for d in docs:
            if M.missing(G[d].get("judgment_date")): continue
            p = cleaned[s][d].get("judgment_date")
            c["correct" if M.match_scalar("judgment_date", p, G[d]["judgment_date"]) else ("wrong" if M.parse_date(p) else "incomplete")] += 1
        J["date_types"][s] = dict(c); L.append(f"| {NAME[s]} | {c['correct']} | {c['wrong']} | {c['incomplete']} |")
    L.append("")

    # 7 cost
    L += ["## 7. Cost\n"]
    for s in ("llm_truncated", "llm_chunked"):
        if s not in preds: continue
        m = [preds[s][d]["_meta"] for d in docs if "_meta" in preds[s][d]]
        calls = sum(int(x.get("calls", 0)) for x in m); lat = sum(float(x.get("latency_s", 0)) for x in m)
        J.setdefault("cost", {})[s] = {"calls": calls, "calls_per_doc": calls / len(m), "latency_s_new_calls": lat}
        L.append(f"- {NAME[s]}: {calls} model calls for {len(m)} documents ({calls/len(m):.2f} per document); summed latency of calls made in the final sessions {lat/60:.1f} min (answers read from the cache count as 0).")
    uf = out.parent / "eval_cache" / "usage.jsonl"
    if not uf.exists(): uf = Path("eval_cache/usage.jsonl")
    if uf.exists():
        rows = [json.loads(x) for x in uf.read_text(encoding="utf-8").splitlines() if x.strip()]
        pt = sum(int(r.get("prompt_tokens") or 0) for r in rows); ct = sum(int(r.get("completion_tokens") or 0) for r in rows)
        J["tokens"] = {"calls": len(rows), "prompt": pt, "completion": ct, "total": pt + ct}
        L.append(f"- Usage log: {len(rows)} calls, {pt:,} prompt tokens + {ct:,} completion tokens = {pt+ct:,} tokens ({(pt+ct)/len(rows):,.0f} per call).")
    L.append("")

    # error listing
    with open(out / f"errors__{tag}.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh); w.writerow(["doc_id", "system", "field", "score", "gold", "predicted"])
        for s in systems:
            for d in docs:
                for f in M.ALL_FIELDS:
                    v = sc[s][d].get(f)
                    if v is None or v >= 1.0: continue
                    src = "case_number" if f == "case_number_strict" else f
                    w.writerow([d, s, f, f"{v:.2f}", json.dumps(G[d].get(src), ensure_ascii=False), json.dumps(cleaned[s][d].get(src), ensure_ascii=False)])
    (out / f"analysis__{tag}.md").write_text("\n".join(L), encoding="utf-8")
    (out / f"analysis__{tag}.json").write_text(json.dumps(J, indent=1, default=str), encoding="utf-8")
    print("\n".join(L)); print(f"\nWrote analysis__{tag}.md, analysis__{tag}.json and errors__{tag}.csv in {out}")

if __name__ == "__main__":
    main()
