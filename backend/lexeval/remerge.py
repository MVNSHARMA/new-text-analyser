"""Build llm_chunked_v2 predictions from the saved chunk answers of llm_chunked (NO API calls).
  python -m lexeval.remerge eval_out_dev openai/gpt-oss-120b"""
import json, sys
from pathlib import Path
from .extractors import merge_chunk_results_v2, DEFAULT

def main():
    out, model = Path(sys.argv[1]), sys.argv[2]
    tag = model.replace("/", "_")
    src = out / "predictions" / f"llm_chunked__{tag}.json"
    dst = out / "predictions" / f"llm_chunked_v2__{tag}.json"
    preds = json.load(open(src)); new = {}; skipped = []
    for d, p in preds.items():
        meta = p.get("_meta", {})
        cr = meta.get("chunk_results")
        if "error" in meta or cr is None:
            skipped.append(d); continue
        merged = merge_chunk_results_v2(cr) if cr else dict(DEFAULT)
        new[d] = {**merged, "_meta": {**{k: v for k, v in meta.items() if k != "chunk_results"}, "remerged_from": "llm_chunked"}}
    json.dump(new, open(dst, "w"), ensure_ascii=False, indent=1)
    print(f"wrote {dst} ({len(new)} docs); skipped {len(skipped)}: {skipped}")

if __name__ == "__main__":
    main()
