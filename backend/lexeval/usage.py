"""How many Groq tokens has this project used?   python -m lexeval.usage"""
import json, os, time
from pathlib import Path

def main():
    f = Path(os.environ.get("LEXEVAL_CACHE", "eval_cache")) / "usage.jsonl"
    if not f.exists():
        print("no usage log yet"); return
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    now = time.time()
    tot = lambda rs: sum(int(r.get("total_tokens") or 0) for r in rs)
    last24 = [r for r in rows if now - r["t"] < 86400]
    print(f"calls logged: {len(rows)}   tokens logged (all): {tot(rows):,}")
    print(f"last 24 hours: {len(last24)} calls, {tot(last24):,} tokens logged")
    print(f"free-plan limit 200,000 tokens/day for openai/gpt-oss-120b -> about {max(0, 200000 - tot(last24)):,} left "
          f"(counts only calls made with this log; earlier calls are not included)")
if __name__ == "__main__":
    main()
