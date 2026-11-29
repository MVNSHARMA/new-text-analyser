import io, json, os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import _stubs  # noqa: F401
from app.rag.config import get_settings
from app.rag.llm import LLMResult, LLMUnavailable
from app.pipeline_modules import ai_extractor as AX
from app.pipeline_modules.preprocessing import clean_pages
from tests.test_rag import FakeLLM, PAGES, mk_service

DOCS = Path(os.environ.get("LEX_TEST_PDF_DIR", "/home/claude/docs_zip"))

def env(**kw):
    for k, v in kw.items(): os.environ[k] = str(v)

class ExtractionTests(unittest.TestCase):
    def setUp(self): env(EXTRACTION_MODE="chunked", EXTRACT_MAX_WINDOWS=12, EXTRACT_WINDOW_CHARS=6000, CHUNK_TARGET_CHARS=1000, CHUNK_MAX_CHARS=1600)
    def long_text(self, middle_marker="COSTS_MARKER"):
        head = "IN THE HIGH COURT OF KERALA. Writ Petition No. 55 of 2025. " + "Background sentence about the dispute. " * 150
        mid = ("Filler paragraph. " * 200 + "\n\n") * 1 + f"The court awarded costs of Rs 5000 {middle_marker}. " + ("More filler text. " * 400)
        tail = "\n\nFinally the petition is allowed. " * 3
        return head + "\n\n" + mid + "\n\n" + tail
    def fake(self):
        def reply(msgs):
            w = msgs[-1]["content"]
            d = {"court": "High Court of Kerala" if "KERALA" in w else "Not identified"}
            if "COSTS_MARKER" in w: d["penalty_or_relief"] = "Costs of Rs 5000"
            if "petition is allowed" in w: d["judgment_outcome"] = "Allowed"
            return json.dumps(d)
        return FakeLLM(reply)
    def test_chunked_reads_the_middle_truncated_does_not(self):
        text = self.long_text(); pos = text.index("COSTS_MARKER")
        self.assertGreater(len(text), 12000); self.assertTrue(6000 < pos < len(text) - 2000, (pos, len(text)))   # marker is in the part the old code dropped
        out = AX.extract_with_ai(text, llm=self.fake()); m = out.pop("_meta")
        self.assertEqual(out["penalty_or_relief"], "Costs of Rs 5000"); self.assertEqual(out["judgment_outcome"], "Allowed")
        self.assertEqual(out["court"], "High Court of Kerala"); self.assertGreater(m["calls"], 2); self.assertEqual(m["model_used"], "fake-model-1")
        env(EXTRACTION_MODE="truncated")
        out2 = AX.extract_with_ai(text, llm=self.fake()); m2 = out2.pop("_meta")
        self.assertNotEqual(out2["penalty_or_relief"], "Costs of Rs 5000")      # the old behaviour misses it
        self.assertEqual(m2["calls"], 1); self.assertEqual(m2["mode"], "truncated")
    def test_merge_rules(self):
        a = AX._fill({"court": "HC A", "judgment_outcome": "Unknown", "judges": ["J One"], "sections_involved": ["Section 1"]})
        b = AX._fill({"court": "HC B", "judgment_outcome": "Dismissed", "judges": ["j one", "J Two"], "sections_involved": ["Section 2"]})
        m = AX.merge_results([a, b])
        self.assertEqual(m["court"], "HC A"); self.assertEqual(m["judgment_outcome"], "Dismissed"); self.assertEqual(m["judges"], ["J One", "J Two"])
        self.assertEqual(m["sections_involved"], ["Section 1", "Section 2"])
    def test_invalid_outcome_label_normalised(self):
        self.assertEqual(AX._fill({"judgment_outcome": "Partly succeeded"})["judgment_outcome"], "Unknown")
    def test_llm_unavailable_returns_defaults_with_error(self):
        class Down:
            def complete(self, *a, **k): raise LLMUnavailable("no key")
        out = AX.extract_with_ai("some text " * 50, llm=Down()); m = out.pop("_meta")
        self.assertEqual(out["court"], "Not identified"); self.assertIn("no key", m["error"]); self.assertIsNone(m["model_used"])
    def test_bad_json_counted(self):
        out = AX.extract_with_ai("some text " * 50, llm=FakeLLM("not json at all")); m = out.pop("_meta")
        self.assertEqual(m["failed_windows"], 1); self.assertEqual(out["court"], "Not identified")
    def test_window_cap_samples_first_and_last(self):
        text = "\n\n".join(f"WINDOW{i:03d} " + "x. " * 700 for i in range(40)); seen = []
        def reply(msgs): seen.append(msgs[-1]["content"]); return "{}"
        env(EXTRACT_MAX_WINDOWS=12); out = AX.extract_with_ai(text, llm=FakeLLM(reply)); m = out["_meta"]
        self.assertEqual(m["calls"], 12); self.assertGreater(m["windows_skipped"], 0)
        joined = "".join(seen); self.assertIn("WINDOW000", joined); self.assertIn("WINDOW039", joined)

class CleanPagesTests(unittest.TestCase):
    def test_header_removed_only_if_on_three_pages_and_page_numbers_dropped(self):
        pages = [f"CONFIDENTIAL HEADER\nBody of page {i}.\nPage {i} of 4\nSee note.\nSee note.\nSee note." for i in range(1, 5)]
        out = clean_pages(pages)
        self.assertTrue(all("CONFIDENTIAL HEADER" not in p for p in out)); self.assertTrue(all("Page " + str(i + 1) + " of" not in p for i, p in enumerate(out)))
        self.assertTrue(all("See note." not in p for p in out))            # same line on 4 different pages = running header/footer
        self.assertTrue(all(f"Body of page {i + 1}." in p for i, p in enumerate(out)))
    def test_repeated_line_inside_one_page_is_kept(self):
        pages = ["Intro.\nOrdered.\nOrdered.\nOrdered.\nEnd.", "Other page text.", "Third page text."]
        self.assertEqual(clean_pages(pages)[0].count("Ordered."), 3)
    def test_page_boundaries_preserved(self): self.assertEqual(len(clean_pages(["a b c", "d e f", "g h i"])), 3)

class CaseSearchTests(unittest.TestCase):
    def test_hybrid_returns_ranked_unique_cases(self):
        env(EMBEDDING_BACKEND="hashing", VECTOR_BACKEND="numpy")
        from app.rag.case_search import rank_cases
        r = rank_cases("bail application murder accused anticipatory bail", "pre-arrest bail", 3)
        self.assertEqual(len(r), 3); self.assertEqual(len({x["title"] for x in r}), 3)
        self.assertTrue(all(0.0 <= x["similarity_score"] <= 1.0 for x in r))
        self.assertTrue(all(set(x) == {"title", "similarity_score", "issue", "judgment_summary"} for x in r))
    def test_auto_mode_uses_bm25_with_lexical_fallback_embedder(self):
        env(EMBEDDING_BACKEND="hashing", VECTOR_BACKEND="numpy")
        from app.rag.case_search import rank_cases
        self.assertEqual(rank_cases("bail murder", "", 3), rank_cases("bail murder", "", 3, "bm25"))
    def test_modes_run(self):
        from app.rag.case_search import rank_cases
        for mode in ("hybrid", "dense", "bm25"): self.assertTrue(rank_cases("right to privacy Article 21", "", 3, mode))

JSON_REPLY = json.dumps({"judges": ["Justice V. Narasingh"], "complainant": "State of Odisha", "accused": "Bidyabharati Panda",
                         "court": "High Court of Orissa at Cuttack", "case_number": "CNR No. ODHC010788752026", "what_happened": "Pre-arrest bail sought in a murder case.",
                         "crime_or_issue": "Pre-arrest bail in murder case", "sections_involved": ["Section 302 IPC"], "judgment": "Bail rejected.",
                         "judgment_outcome": "Bail Rejected", "judgment_date": "31.10.2026", "penalty_or_relief": "None"})

class PipelineEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); env(LEXANALYZE_DATA_DIR=self.tmp, EMBEDDING_BACKEND="hashing", VECTOR_BACKEND="numpy", EXTRACTION_MODE="chunked", RAG_ENABLED=1, SIMILARITY_BACKEND="hybrid", DATABASE_URL="")
        from app.rag import service as S
        self.svc = mk_service(self.tmp, FakeLLM("The petition was rejected [C1]."))
        S.set_service(self.svc)
        self.patch = mock.patch.object(AX, "GroqLLM", lambda s=None: FakeLLM(JSON_REPLY)); self.patch.start()
    def tearDown(self):
        self.patch.stop(); from app.rag import service as S; S.set_service(None)
    @unittest.skipUnless((DOCS / "doc_1_LexAnalyze.pdf").exists(), "sample PDFs not available")
    def test_text_pdf(self):
        from app import pipeline as PL
        data = (DOCS / "doc_1_LexAnalyze.pdf").read_bytes()
        res = PL.analyze_document(data, "doc_1.pdf", user_id="alice")
        self.assertFalse([e for e in res["errors"] if "failed" in e.lower()], res["errors"])
        self.assertEqual(res["case_overview"]["court"], "High Court of Orissa at Cuttack"); self.assertEqual(res["model_used"], "fake-model-1")
        self.assertTrue(res["rag_indexed"]); self.assertGreater(res["chunk_count"], 0); self.assertEqual(res["page_count"], 3); self.assertEqual(len(res["similar_cases"]), 3)
        self.assertEqual(res["extraction_mode"], "chunked"); self.assertFalse(res["used_ocr"])
        ans = self.svc.ask(res["document_id"], "Who filed the case?", "alice"); self.assertTrue(ans["answered"])
        self.assertTrue(all(1 <= c["page_start"] <= 3 for c in ans["citations"]))
        from app.rag.service import NotFound
        with self.assertRaises(NotFound): self.svc.ask(res["document_id"], "q", "bob")
    @unittest.skipUnless((DOCS / "doc_1_LexAnalyze.pdf").exists(), "sample PDFs not available")
    def test_rag_disabled_and_tfidf_legacy_backend(self):
        from app import pipeline as PL
        env(RAG_ENABLED=0, SIMILARITY_BACKEND="tfidf")
        res = PL.analyze_document((DOCS / "doc_1_LexAnalyze.pdf").read_bytes(), "d.pdf", user_id="alice")
        self.assertFalse(res["rag_indexed"]); self.assertEqual(len(res["similar_cases"]), 3)
    def test_unreadable_pdf_reports_error_not_crash(self):
        from app import pipeline as PL
        res = PL.analyze_document(b"%PDF-1.4 not really a pdf", "bad.pdf", user_id="alice")
        self.assertTrue(any("Analysis failed" in e or "failed" in e for e in res["errors"])); self.assertEqual(res["case_overview"]["court"], "")
    @unittest.skipUnless(shutil.which("tesseract") and shutil.which("pdftoppm"), "tesseract/poppler not installed")
    def test_scanned_pdf_uses_ocr_and_keeps_pages(self):
        from PIL import Image, ImageDraw, ImageFont
        from app import pipeline as PL
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34) if os.path.exists("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") else ImageFont.load_default()
        def page(lines):
            im = Image.new("L", (1700, 2200), 255); d = ImageDraw.Draw(im)
            for i, ln in enumerate(lines): d.text((120, 150 + i * 80), ln, fill=0, font=font)
            return im
        p1 = page(["IN THE HIGH COURT OF KERALA AT ERNAKULAM", "WRIT PETITION No. 4567 of 2025", "The petitioner seeks a direction to the respondent authority.", "The matter was heard on the first of March."] + ["The petitioner submits that the order is arbitrary and unlawful."] * 6)
        p2 = page(["JUDGMENT", "The writ petition is allowed and the impugned order is quashed.", "The respondent shall pay costs to the petitioner."] + ["Accordingly the court directs the authority to reconsider the case."] * 6)
        buf = io.BytesIO(); p1.save(buf, "PDF", resolution=200, save_all=True, append_images=[p2]); data = buf.getvalue()
        pages, used_ocr, n, errs = PL._extract_pages_and_meta(data)
        self.assertTrue(used_ocr, errs); self.assertEqual(n, 2); self.assertEqual(len(pages), 2)
        self.assertIn("kerala", pages[0].lower()); self.assertIn("quashed", pages[1].lower())
        res = PL.analyze_document(data, "scan.pdf", user_id="alice"); self.assertTrue(res["used_ocr"]); self.assertTrue(res["rag_indexed"])
        ch = self.svc.get_chunks(res["document_id"], "alice"); self.assertEqual({c["page_start"] for c in ch} | {c["page_end"] for c in ch}, {1, 2})

class RouteTests(unittest.TestCase):
    def setUp(self):
        from app.rag import service as S; self.S = S
    def tearDown(self): self.S.set_service(None)
    def test_ask_handler_errors_and_ratelimit(self):
        from app.routes import rag_routes as R
        from fastapi import HTTPException
        class Svc:
            def __init__(self, exc=None): self.exc = exc
            def ask(self, *a, **k):
                if self.exc: raise self.exc
                return {"answered": True, "answer": "ok [C1].", "citations": []}
        req = R.AskRequest(document_id="d1", question="q?", top_k=5, history=[])
        self.S.set_service(Svc()); self.assertTrue(R.ask(req, user_id="u-ok")["answered"])
        from app.rag.service import NotFound
        self.S.set_service(Svc(NotFound("x")))
        with self.assertRaises(HTTPException) as c: R.ask(req, user_id="u1")
        self.assertEqual(c.exception.status_code, 404)
        self.S.set_service(Svc(LLMUnavailable("down")))
        with self.assertRaises(HTTPException) as c: R.ask(req, user_id="u2")
        self.assertEqual(c.exception.status_code, 503)
        self.S.set_service(Svc())
        with self.assertRaises(HTTPException) as c:
            for _ in range(31): R.ask(req, user_id="u-spam")
        self.assertEqual(c.exception.status_code, 429)
    def test_main_registers_routers_and_passes_user_id(self):
        import ast
        src = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(); ast.parse(src)
        for needle in ("include_router(rag_router)", "include_router(ai_router)", "user_id=user_id", "from app.deps import require_auth"): self.assertIn(needle, src)
    def test_ai_routes_use_configured_model_and_auth(self):
        import ast
        src = (Path(__file__).resolve().parents[1] / "app" / "routes" / "ai_routes.py").read_text(); ast.parse(src)
        self.assertNotIn("qwen", src); self.assertEqual(src.count("Depends(require_auth)"), 3)

if __name__ == "__main__":
    unittest.main()
