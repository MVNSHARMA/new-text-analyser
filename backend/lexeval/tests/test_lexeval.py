"""Unit tests on TOY data to check the code is correct. These are NOT experimental results.
Run:  cd backend && python -m unittest lexeval.tests.test_lexeval -v"""
import unittest
from lexeval import metrics as M
from lexeval.extractors import split_chunks, merge_chunk_results, fill_defaults
from lexeval import retrieval as R

class T(unittest.TestCase):
    def test_names_and_lists(self):
        self.assertTrue(M.match_scalar("complainant", "Hon'ble Mr. A. Kumar", "A Kumar"))
        self.assertFalse(M.match_scalar("complainant", "State of X", "A Kumar"))
        self.assertEqual(M.match_list("judges", ["Justice D.Y. Chandrachud"], ["D Y Chandrachud", "A S Bopanna"]), (1, 0, 1))
        self.assertEqual(M.match_list("sections_involved", ["Section 420 IPC"], ["420 IPC"]), (1, 0, 0))
    def test_case_number_and_date(self):
        self.assertTrue(M.match_scalar("case_number", "Civil Appeal No. 1234 of 2019", "C.A. No 1234 of 2019"))
        self.assertFalse(M.match_scalar("case_number_strict", "Civil Appeal No. 1234 of 2019", "C.A. No 1234 of 2019"))
        self.assertTrue(M.match_scalar("judgment_date", "12th March, 2020", "12/03/2020"))
    def test_missing_prediction_scores_zero_missing_gold_skipped(self):
        s, _, _ = M.score_document({"court": "Not identified"}, {"court": "High Court of X", "accused": None}, "")
        self.assertEqual(s["court"], 0.0); self.assertIsNone(s["accused"])
    def test_grounding_flags_invented_items(self):
        n, bad = M.grounding({"case_number": "Writ Petition No. 999 of 2001", "judges": ["Ghost Person"]},
                             "writ petition no 12 of 2001 before justice ravi")
        self.assertEqual((n, bad), (2, 2))
    def test_cer_wer(self):
        self.assertEqual(M.cer("abc", "abc"), 0.0); self.assertAlmostEqual(M.cer("abd", "abc"), 1 / 3)
        self.assertEqual(M.wer("a b c", "a x c"), 1 / 3)
    def test_bootstrap_ci_contains_mean(self):
        xs = [1, 0, 1, 1, 0, 1, 1, 1]; lo, hi = M.boot_ci(xs); self.assertTrue(lo <= M.mean(xs) <= hi)
    def test_chunking_covers_text_and_merge_rules(self):
        text = ("para %d\n" % 1) * 3000; ch = split_chunks(text, 6000, 500)
        self.assertGreater(len(ch), 1); self.assertTrue(all(len(c) <= 6000 for c in ch)); self.assertTrue(ch[0] in text and ch[-1] in text)
        a = fill_defaults({"court": "HC Delhi", "judgment_outcome": "Unknown", "sections_involved": ["Section 302 IPC"]})
        b = fill_defaults({"court": "Not identified", "judgment_outcome": "Dismissed", "sections_involved": ["section 302 ipc", "Section 34 IPC"]})
        m = merge_chunk_results([a, b])
        self.assertEqual(m["court"], "HC Delhi"); self.assertEqual(m["judgment_outcome"], "Dismissed")
        self.assertEqual(len(m["sections_involved"]), 2)
    def test_retrieval_metrics_and_bm25(self):
        ids = ["a", "b", "c"]; texts = ["murder section 302 ipc trial", "murder section 302 ipc appeal", "contract breach damages"]
        for S in (R.sims_bm25(ids, texts), R.sims_tfidf(ids, texts)):
            self.assertEqual(R.rank(S, ids)["a"][0], "b")
        pq = R.metrics_for({"a": ["b", "c"]}, {"a": {"b": 2}}); self.assertEqual(pq["a"]["MRR"], 1.0); self.assertEqual(pq["a"]["nDCG@3"], 1.0)

if __name__ == "__main__":
    unittest.main()
