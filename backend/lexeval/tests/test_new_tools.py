"""Tests for parse_exports, review sheet/gold round trip and rag_eval. Run from backend/:  python -m unittest lexeval.tests.test_new_tools"""
import csv, json, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests import _stubs  # noqa: F401
DOCS = Path(os.environ.get("LEX_TEST_PDF_DIR", "/home/claude/docs_zip"))

@unittest.skipUnless((DOCS / "doc_20_LexAnalyze.pdf").exists(), "sample export PDFs not available")
class ParseExports(unittest.TestCase):
    def test_parse_known_export(self):
        from lexeval.parse_exports import parse_export
        d = parse_export(DOCS / "doc_20_LexAnalyze.pdf")
        self.assertEqual(d["court"], "High Court of Andhra Pradesh"); self.assertEqual(d["source_pages"], 33); self.assertFalse(d["source_used_ocr"])
        self.assertEqual(d["judges"], ["Justice Maheswara Rao Kuncham"]); self.assertEqual(len(d["lawyers"]), 4)
        self.assertEqual(d["sections_involved"], ["Article 14 of the Constitution", "Article 21 of the Constitution"])
        self.assertEqual(d["judgment_date"], "29.10.2026"); self.assertEqual(len(d["similar_cases"]), 3)
        self.assertTrue(d["case_number"].startswith("WRIT PETITION Nos: 10409"))
    def test_all_exports_parse(self):
        from lexeval.parse_exports import parse_dir
        res = parse_dir(DOCS); self.assertGreaterEqual(len(res), 30)
        for k, v in res.items():
            for f in ("court", "case_number", "complainant", "accused", "what_happened", "judgment"): self.assertTrue(v.get(f), (k, f))

class ReviewSheet(unittest.TestCase):
    def test_roundtrip(self):
        from lexeval.make_review_sheet import make_sheet, build_gold
        tmp = Path(tempfile.mkdtemp()); preds = {"d1": {"court": "HC X", "case_number": "WP 1 of 2020", "judges": ["A", "B"], "sections_involved": ["Section 302 IPC"]}}
        (tmp / "p.json").write_text(json.dumps(preds)); n = make_sheet(tmp / "p.json", tmp / "s.csv"); self.assertEqual(n, 9)
        rows = list(csv.DictReader(open(tmp / "s.csv", encoding="utf-8-sig")))
        for r in rows:
            if r["field"] == "court": r["verified_value"] = "High Court X"
            if r["field"] == "judges": r["verified_value"] = "A | B | C"
            if r["field"] == "accused": r["verified_value"] = "ABSENT"
        with open(tmp / "s2.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
        g = build_gold(tmp / "s2.csv", tmp / "g.json")["d1"]
        self.assertEqual(g["court"], "High Court X"); self.assertEqual(g["judges"], ["A", "B", "C"]); self.assertIsNone(g["accused"]); self.assertNotIn("case_number", g)

class RagEval(unittest.TestCase):
    def test_retrieval_and_answering_metrics(self):
        os.environ["EMBEDDING_BACKEND"] = "hashing"
        from lexeval.rag_eval import run_rag_eval, evidence_span, fixed_chunks, markdown
        from app.rag.embeddings import HashingEmbedder
        from tests.test_rag import PAGES, FakeLLM
        docs = {"d1": PAGES}
        qa = [{"doc_id": "d1", "question": "Why was the bail application rejected?", "answerable": True,
               "evidence": ["the co-accused's bail was rejected and the order was affirmed by the Apex Court"], "answer_keywords": ["co-accused"]},
              {"doc_id": "d1", "question": "When was the charge sheet filed?", "answerable": True, "evidence": ["The charge  sheet was filed on 01.06.2026"]},
              {"doc_id": "d1", "question": "What is the boiling point of water?", "answerable": False},
              {"doc_id": "d1", "question": "Bad evidence?", "answerable": True, "evidence": ["this sentence is not in the document"]}]
        llm = FakeLLM(lambda m: "INSUFFICIENT_EVIDENCE" if "boiling" in m[-1]["content"] else "The application was rejected because the co-accused's bail was rejected [C1].")
        res = run_rag_eval(docs, qa, HashingEmbedder(), ("semantic", "fixed500"), 5, llm)
        for ck in ("semantic", "fixed500"):
            h = res["retrieval"][ck]["hybrid"]; self.assertEqual(h["n_questions"], 2); self.assertGreaterEqual(h["hitk"][0], 0.5)
            a = res["answering"][ck]; self.assertEqual(a["correct_refusal_rate"], 1.0); self.assertEqual(a["answerable_q"], 2)
        self.assertEqual(len(res["skipped_no_evidence"]), 1); self.assertIn("Hit@1", markdown(res, "hashing-512"))
        self.assertIsNotNone(evidence_span("a  b\nc", "a b c")); self.assertTrue(all(len(c.text) <= 500 for c in fixed_chunks(PAGES, 500)))

class ScorePredictions(unittest.TestCase):
    def test_scoring_and_comparison(self):
        from lexeval import score_predictions as SP
        pred = {"d1": {"court": "High Court of Kerala", "case_number": "WP 1 of 2020", "judges": ["A B"], "source_pages": 2},
                "d2": {"court": "High Court of Delhi", "case_number": "WP 9 of 2021", "judges": ["C D"], "source_pages": 20}}
        gold = {"d1": {"court": "High Court of Kerala", "case_number": "WP 1 of 2020", "judges": ["A B"]},
                "d2": {"court": "High Court of Madras", "case_number": "WP 9 of 2021", "judges": ["C D"]}, "d3": {"court": "x"}}
        res, ids = SP.score(pred, gold); self.assertEqual(ids, ["d1", "d2"])
        self.assertEqual(res["fields"]["court"]["mean"], 0.5); self.assertEqual(res["fields"]["case_number"]["mean"], 1.0)
        self.assertEqual(res["fields"]["judges"]["mean"], 1.0)
        better = {"d1": pred["d1"], "d2": {**pred["d2"], "court": "High Court of Madras"}}
        r2, _ = SP.score(better, gold); self.assertGreater(r2["macro_mean"], res["macro_mean"])
        self.assertEqual(SP.page_bin(2), "<=2 pages"); self.assertEqual(SP.page_bin(20), ">8 pages")
        txt = SP.report("old", res, ids, pred); self.assertIn("court", txt); self.assertIn(">8 pages", txt)

if __name__ == "__main__":
    unittest.main()
