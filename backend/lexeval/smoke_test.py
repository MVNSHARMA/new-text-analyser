"""Try ONE document with ONE model before a long run.
  python -m lexeval.smoke_test eval_data/docs/doc_001.pdf openai/gpt-oss-120b
Prints the extracted fields, whether the JSON parsed, and why the model stopped (finish_reason)."""
import json, sys, tempfile
from pathlib import Path
from . import llm
from .extractors import llm_truncated
from .run_extraction import load_text

def main():
    pdf, model = Path(sys.argv[1]), sys.argv[2]
    text = load_text(pdf, Path(tempfile.mkdtemp()))
    print(f"document: {pdf.name}, {len(text)} characters")
    pred, meta = llm_truncated(text, model=model)
    print("\nmeta:", {k: v for k, v in meta.items()})
    print("last call:", {"finish_reason": llm.LAST.get("finish_reason"), "output_chars": llm.LAST.get("chars"), "usage": str(llm.LAST.get("usage"))[:200]})
    print("\nextracted:\n" + json.dumps({k: v for k, v in pred.items() if k not in ("what_happened", "judgment", "penalty_or_relief")}, indent=1, ensure_ascii=False))
    if meta.get("parse_failed"):
        print("\nPROBLEM: the answer could not be read as JSON (all fields became defaults).")
if __name__ == "__main__":
    main()
