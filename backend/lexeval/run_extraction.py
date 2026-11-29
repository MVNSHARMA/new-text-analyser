"""
Run the extraction evaluation.

  cd backend
  export GROQ_API_KEY=...
  python -m lexeval.run_extraction --docs eval_data/docs --gold eval_data/gold.json \
      --model llama-3.3-70b-versatile --systems regex,llm_truncated,llm_chunked --out eval_out

docs/<doc_id>.pdf (or .txt) must exist for every id in gold.json (ids starting with EXAMPLE are skipped).
Reports use ONE fixed model per run; run again with --model <other> to compare models.
"""
from __future__ import annotations
import argparse, csv, json, os, random, sys, time
from pathlib import Path
from typing import Any, Dict

from . import metrics as M
from .extractors import SYSTEMS, SUPPORTED_FIELDS

def load_text(path: Path, cache: Path) -> str:
    c = cache / (path.stem + ".txt")
    if c.exists(): return c.read_text(encoding="utf-8")
    if path.suffix.lower() == ".txt":
        text = path.read_text(encoding="utf-8")
    else:
        from app.pipeline import _extract_text_and_meta            # same extraction as the app
        from app.pipeline_modules.preprocessing import clean_extracted_text
        raw, *_ = _extract_text_and_meta(path.read_bytes())
        text = clean_extracted_text(raw)
    c.write_text(text, encoding="utf-8")
    return text

def fmt(x: float) -> str: return "–" if x != x else f"{x:.3f}"

def markdown_report(model: str, results: Dict[str, Any], diffs: Dict[str, Any]) -> str:
    L = [f"# Extraction results (model: `{model}`)\n", "## Field-level accuracy / F1 (mean [95% bootstrap CI], n docs)\n"]
    systems = list(results)
    L.append("| Field | " + " | ".join(systems) + " |"); L.append("|---|" + "---|" * len(systems))
    for f in M.ALL_FIELDS:
        row = []
        for s in systems:
            r = results[s]["fields"].get(f)
            row.append(f"{fmt(r['mean'])} [{fmt(r['ci'][0])}, {fmt(r['ci'][1])}] (n={r['n']})" if r else "n/a")
        L.append(f"| {f} | " + " | ".join(row) + " |")
    L.append("| **macro mean** | " + " | ".join(fmt(results[s]["macro_mean"]) for s in systems) + " |")
    L.append("\n## Unsupported-output rate (predicted items not found in the source text; lower is better)\n")
    for s in systems:
        g = results[s]["grounding"]; L.append(f"- {s}: {fmt(g['unsupported_rate'])} ({g['ungrounded']}/{g['items']} items)")
    L.append("\n## Macro score by document length (tests the truncation concern)\n")
    L.append("| Length | " + " | ".join(systems) + " |"); L.append("|---|" + "---|" * len(systems))
    for b in ["<=8k", "8k-30k", ">30k"]:
        L.append(f"| {b} | " + " | ".join(
            (lambda r: f"{fmt(r['macro_mean'])} (n={r['n_docs']})" if r else "n/a")(results[s]["by_length"].get(b)) for s in systems) + " |")
    L.append("\n## Paired bootstrap differences in per-document macro score\n")
    for k, v in diffs.items():
        L.append(f"- {k}: " + (", ".join(f"{a}={fmt(b) if isinstance(b, float) else b}" for a, b in v.items())))
    return "\n".join(L) + "\n"

def main() -> None:
    from .llm import DailyLimitReached
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", required=True); ap.add_argument("--gold", required=True)
    ap.add_argument("--model", default=os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"))
    ap.add_argument("--systems", default="regex,llm_truncated,llm_chunked,llm_semantic")
    ap.add_argument("--out", default="eval_out"); ap.add_argument("--sleep", type=float, default=1.0)
    ap.add_argument("--resume", action="store_true"); ap.add_argument("--rating-sheet", action="store_true")
    a = ap.parse_args()

    out = Path(a.out); (out / "text_cache").mkdir(parents=True, exist_ok=True); (out / "predictions").mkdir(exist_ok=True)
    gold = {k: v for k, v in json.load(open(a.gold, encoding="utf-8")).items() if not k.startswith(("EXAMPLE", "_"))}
    docs = Path(a.docs); texts: Dict[str, str] = {}
    for d in gold:
        p = next((q for q in (docs / f"{d}.pdf", docs / f"{d}.txt") if q.exists()), None)
        if p is None: sys.exit(f"missing document file for id {d}")
        texts[d] = load_text(p, out / "text_cache")

    results, diffs, tag = {}, {}, a.model.replace("/", "_")
    for s in a.systems.split(","):
        pf = out / "predictions" / f"{s}__{tag}.json"
        preds = json.load(open(pf)) if (a.resume and pf.exists()) else {}
        preds = {k: v for k, v in preds.items() if 'error' not in v.get('_meta', {})}   # retry failed docs on --resume
        for i, d in enumerate(sorted(gold), 1):
            if d in preds: continue
            try: pred, meta = SYSTEMS[s](texts[d], model=a.model)
            except DailyLimitReached as e:
                print(f"\nSTOPPED at {s} {i}/{len(gold)} {d}: {str(e)[:300]}\nNothing is lost: finished documents and answered windows are saved. Run the same command again later.", flush=True)
                sys.exit(2)
            except Exception as e:  # noqa: BLE001  record failures; do not drop them silently
                from .extractors import DEFAULT
                pred, meta = dict(DEFAULT), {"error": f"{type(e).__name__}: {e}"}
            preds[d] = {**pred, "_meta": meta}
            print(f"[{s}] {i}/{len(gold)} {d} {meta.get('error', '')}", flush=True)
            json.dump(preds, open(pf, "w"), ensure_ascii=False, indent=1)
            if s != "regex": time.sleep(a.sleep)
        clean = {d: {k: v for k, v in p.items() if k != "_meta"} for d, p in preds.items()}
        results[s] = M.score_system(clean, gold, texts, SUPPORTED_FIELDS.get(s))
        n_err = sum(1 for p in preds.values() if "error" in p.get("_meta", {}))
        print(f"{s}: macro={results[s]['macro_mean']:.3f}  failed_calls={n_err}")
    if "llm_truncated" in results and "llm_chunked" in results:
        diffs["chunked - truncated"] = M.paired_bootstrap(results["llm_chunked"]["doc_macro"], results["llm_truncated"]["doc_macro"])
    if "llm_chunked_v2" in results and "llm_truncated" in results:
        diffs["chunked_v2 - truncated"] = M.paired_bootstrap(results["llm_chunked_v2"]["doc_macro"], results["llm_truncated"]["doc_macro"])
    if "llm_chunked_v2" in results and "llm_chunked" in results:
        diffs["chunked_v2 - chunked"] = M.paired_bootstrap(results["llm_chunked_v2"]["doc_macro"], results["llm_chunked"]["doc_macro"])
    if "llm_truncated" in results and "regex" in results:
        diffs["truncated - regex"] = M.paired_bootstrap(results["llm_truncated"]["doc_macro"], results["regex"]["doc_macro"])
    (out / f"results__{tag}.md").write_text(markdown_report(a.model, results, diffs), encoding="utf-8")
    json.dump({s: {k: v for k, v in r.items() if k != "doc_macro"} for s, r in results.items()},
              open(out / f"results__{tag}.json", "w"), indent=1)
    print(f"\nWrote {out}/results__{tag}.md")

    if a.rating_sheet:  # blinded human rating sheet for free-text fields (faithfulness / completeness 1-5)
        rng = random.Random(0); rows = []
        for d in sorted(gold):
            sys_names = [s for s in results if s != "regex"]; rng.shuffle(sys_names)
            for lab, s in zip("ABCDE", sys_names):
                p = json.load(open(out / "predictions" / f"{s}__{tag}.json")).get(d, {})
                rows.append({"doc_id": d, "label": lab, "what_happened": p.get("what_happened"), "judgment": p.get("judgment"),
                             "faithfulness_1to5": "", "completeness_1to5": "", "contains_error_Y_N": "", "_system_key": s})
        with open(out / "rating_sheet_PRIVATE_key_in_last_column.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

if __name__ == "__main__":
    main()
