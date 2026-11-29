"""
Create a CSV that a person fills in to produce VERIFIED ground truth from tool outputs, and turn the filled sheet into gold.json.

  python -m lexeval.make_review_sheet sheet  predictions.json  review_sheet.csv
      -> rows: doc_id, field, tool_value, verified_value (EMPTY - you fill), note
  python -m lexeval.make_review_sheet gold   review_sheet.csv  gold.json
      -> builds gold.json from rows whose verified_value is filled

How to fill the sheet (open the ORIGINAL judgment PDF, not the export):
  * tool value is correct          -> copy it into verified_value
  * tool value is wrong/incomplete -> type the correct value as written in the judgment
  * the information is not in the document -> type ABSENT
  * lists (judges, lawyers, sections_involved) -> separate items with " | "
  * judgment_outcome: choose one of Convicted | Acquitted | Bail Granted | Bail Rejected | Allowed | Dismissed | Directions Issued | Unknown
Rows you leave empty are NOT used. Do not use the tool value without checking it: that would make the evaluation circular.
"""
from __future__ import annotations
import csv, json, sys
from pathlib import Path

FIELDS = ["case_number", "court", "complainant", "accused", "judges", "lawyers", "sections_involved", "judgment_date", "judgment_outcome"]
LISTS = {"judges", "lawyers", "sections_involved"}

def make_sheet(pred_path: Path, out_path: Path) -> int:
    preds = json.loads(Path(pred_path).read_text(encoding="utf-8")); n = 0
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["doc_id", "field", "tool_value", "verified_value", "note"])
        for doc_id, p in preds.items():
            for fld in FIELDS:
                v = p.get(fld, "")
                v = " | ".join(v) if isinstance(v, list) else (v or "")
                w.writerow([doc_id, fld, v, "", ""]); n += 1
    return n

def build_gold(sheet_path: Path, out_path: Path) -> dict:
    gold: dict = {}
    with open(sheet_path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            v = (r.get("verified_value") or "").strip()
            if not v: continue
            doc = gold.setdefault(r["doc_id"], {}); fld = r["field"]
            if v.upper() == "ABSENT": doc[fld] = [] if fld in LISTS else None
            elif fld in LISTS: doc[fld] = [x.strip() for x in v.split("|") if x.strip()]
            else: doc[fld] = v
    Path(out_path).write_text(json.dumps(gold, indent=1, ensure_ascii=False), encoding="utf-8"); return gold

if __name__ == "__main__":
    mode, a, b = sys.argv[1:4]
    if mode == "sheet": print(f"wrote {make_sheet(Path(a), Path(b))} rows to {b}")
    elif mode == "gold": g = build_gold(Path(a), Path(b)); print(f"gold for {len(g)} documents -> {b}")
    else: sys.exit(__doc__)
