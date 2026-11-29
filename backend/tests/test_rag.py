import json, os, shutil, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import _stubs  # noqa: F401
import numpy as np
from app.rag import chunker as CK
from app.rag.config import get_settings
from app.rag.embeddings import HashingEmbedder, get_embedder
from app.rag.llm import LLMResult, LLMUnavailable
from app.rag.metadata_store import MetadataStore
from app.rag.qa import answer_question, verify_answer, INSUFFICIENT
from app.rag.retriever import HybridRetriever
from app.rag.service import NotFound, RagService
from app.rag.vector_store import VectorIndex, safe_id

PAGE1 = """IN THE HIGH COURT OF ORISSA AT CUTTACK

BAIL APPLICATION No. 1234 of 2026

JUDGMENT

1. The petitioner, Mr. Ram Kumar, seeks pre-arrest bail under Section 438 Cr.P.C. in connection with FIR No. 45 of 2026 registered under Sections 302/120-B I.P.C. The learned counsel, Mr. B.P. Pradhan, submitted that the petitioner is innocent. Dr. S. Panda, appearing for the State, opposed the prayer.

2. The prosecution case is that the deceased was found dead on 12.03.2026. The investigating officer recorded statements of fifteen witnesses. The charge sheet was filed on 01.06.2026 under Sections 285 and 304-A I.P.C. instead of Section 302 I.P.C."""
PAGE2 = """3. Having heard the parties, this Court finds that the co-accused's bail was rejected and the order was affirmed by the Apex Court. There are no distinguishing features. Accordingly, the application is rejected.

ORDER

The bail application stands dismissed. Pending applications, if any, are disposed of."""
PAGES = [PAGE1, PAGE2]

class FakeLLM:
    def __init__(self, reply): self.reply, self.calls = reply, []
    def complete(self, messages, max_tokens=800, temperature=0.0):
        self.calls.append(messages); r = self.reply(messages) if callable(self.reply) else self.reply
        return LLMResult(r, "fake-model-1")

def mk_service(tmp, llm=None):
    os.environ["LEXANALYZE_DATA_DIR"] = tmp; os.environ["EMBEDDING_BACKEND"] = "hashing"; os.environ["VECTOR_BACKEND"] = "numpy"
    s = get_settings()
    return RagService(s, embedder=HashingEmbedder(), llm=llm, store=MetadataStore(s))

class ChunkerTests(unittest.TestCase):
    def test_slices_sizes_pages(self):
        doc, starts = CK.join_pages(PAGES)
        for tgt, mx in ((300, 500), (1000, 1600)):
            ch = CK.chunk_pages(PAGES, tgt, mx)
            self.assertTrue(ch)
            for c in ch:
                self.assertEqual(doc[c.char_start:c.char_end].strip(), c.text)
                self.assertLessEqual(len(c.text), mx + 5)
                self.assertEqual(c.page_start, 1 if c.char_start < starts[1] else 2)
    def test_no_split_after_abbreviations(self):
        for c in CK.chunk_pages(PAGES, 300, 500):
            self.assertNotEqual(c.text.split()[0], "S.", c.text[:40])
            self.assertNotIn(c.text.split()[0], ("Panda", "Pradhan", "Kumar"))
    def test_sentence_splitter_legal_abbreviations(self):
        t = "The learned counsel, Mr. B.P. Pradhan, submitted that Dr. S. Panda is wrong under Section 302 I.P.C. The Court agreed. See FIR No. 45 of 2026. Bail was refused!"
        got = [t[a:b] for a, b in CK._sentences(t, 0)]
        self.assertEqual(got, ["The learned counsel, Mr. B.P. Pradhan, submitted that Dr. S. Panda is wrong under Section 302 I.P.C. The Court agreed.",
                               "See FIR No. 45 of 2026.", "Bail was refused!"])
        self.assertEqual(len([t2 for t2 in CK._sentences("He said so. She agreed. They left.", 0)]), 3)
    def test_heading_starts_new_chunk_and_section_label(self):
        ch = CK.chunk_pages(PAGES, 1000, 1600)
        self.assertTrue(any(c.text.startswith("ORDER") and c.section == "ORDER" for c in ch))
    def test_everything_is_covered(self):
        doc, _ = CK.join_pages(PAGES); ch = CK.chunk_pages(PAGES, 300, 500)
        covered = set()
        for c in ch: covered |= set(range(c.char_start, c.char_end))
        missing = [i for i, t in enumerate(doc) if not t.isspace() and i not in covered]
        self.assertEqual(missing, [])
    def test_giant_sentence_hard_split(self):
        ch = CK.chunk_pages(["word " * 2000], 300, 500); self.assertGreater(len(ch), 5)
        self.assertTrue(all(len(c.text) <= 505 for c in ch))
    def test_empty(self): self.assertEqual(CK.chunk_pages(["", "   "]), [])
    def test_group_for_extraction(self):
        ch = CK.chunk_pages(["Para one. " * 200 + "\n\n" + "Para two. " * 200], 500, 800)
        w = CK.group_for_extraction(ch, 1500); self.assertTrue(all(len(x) <= 1500 + 900 for x in w)); self.assertGreater(len(w), 1)

class VectorTests(unittest.TestCase):
    def test_hashing_properties(self):
        e = HashingEmbedder(); a, b, c = e.embed(["bail rejected petitioner", "bail was rejected for the petitioner", "income tax assessment appeal"])
        self.assertAlmostEqual(float(np.linalg.norm(a)), 1.0, places=5); self.assertGreater(a @ b, a @ c)
        self.assertTrue(np.array_equal(e.embed(["x y z"]), e.embed(["x y z"])))
    def test_index_roundtrip_and_errors(self):
        e = HashingEmbedder(); idx = VectorIndex(e.dim, "numpy", e.name); idx.add(["a", "b"], e.embed(["bail", "tax"]))
        d = Path(tempfile.mkdtemp()); idx.save(d); li = VectorIndex.load(d)
        self.assertEqual(li.search(e.embed(["bail"])[0], 1)[0][0], "a")
        with self.assertRaises(ValueError): idx.add(["c"], np.zeros((1, 7), dtype=np.float32))
        with self.assertRaises(ValueError): safe_id("../etc/passwd")
    def test_retriever_modes_and_guard(self):
        e = HashingEmbedder(); texts = ["bail rejected", "maintenance mediation settlement", "income tax assessment"]
        r = HybridRetriever(["a", "b", "c"], texts, e, vector_backend="numpy")
        for mode in ("hybrid", "dense", "bm25"): self.assertEqual(r.search("tax assessment", 1, mode)[0].id, "c")
        with self.assertRaises(ValueError): HybridRetriever(["a"], ["x"], HashingEmbedder(64), index=r.index)

def chunks_of(pages=PAGES, t=300, m=500):
    ch = CK.chunk_pages(pages, t, m); return ch, {c.chunk_id: c for c in ch}

class QATests(unittest.TestCase):
    def setUp(self):
        self.ch, self.by = chunks_of(); e = HashingEmbedder()
        self.r = HybridRetriever([c.chunk_id for c in self.ch], [c.text for c in self.ch], e, vector_backend="numpy")
    def hits(self, q): return self.r.search(q, 3)
    def test_grounded_answer_with_pages(self):
        h = self.hits("why was the bail application rejected co-accused Apex Court")
        lab = None
        llm = FakeLLM(lambda m: "The bail was rejected because the co-accused's bail was rejected and affirmed by the Apex Court [C1].")
        out = answer_question("why was bail rejected?", h, self.by, llm)
        self.assertTrue(out["answered"]); self.assertTrue(out["grounded"], out); self.assertEqual(out["model"], "fake-model-1")
        self.assertEqual(out["citations"][0]["page_start"], 2)
    def test_invalid_citation_dropped_and_flagged(self):
        out = answer_question("q", self.hits("bail rejected Apex Court"), self.by, FakeLLM("The bail was rejected [C9]."))
        self.assertIn("C9", out["invalid_citations"]); self.assertFalse(out["grounded"]); self.assertIn("warning", out)
    def test_uncited_sentence_flagged(self):
        out = answer_question("q", self.hits("bail rejected Apex Court"), self.by, FakeLLM("The bail was rejected by the Apex Court."))
        self.assertFalse(out["grounded"]); self.assertEqual(out["unsupported_sentences"][0]["reason"], "no citation")
    def test_fabricated_number_flagged(self):
        out = answer_question("q", self.hits("charge sheet filed sections"), self.by, FakeLLM("The charge sheet was filed under Section 999 I.P.C. [C1]."))
        self.assertFalse(out["grounded"]); self.assertIn("number", out["unsupported_sentences"][0]["reason"])
    def test_unsupported_content_flagged(self):
        out = answer_question("q", self.hits("bail rejected Apex Court"), self.by, FakeLLM("The petitioner was sentenced to ten years imprisonment [C1]."))
        self.assertFalse(out["grounded"])
    def test_refusal(self):
        out = answer_question("q", self.hits("bail"), self.by, FakeLLM(INSUFFICIENT))
        self.assertFalse(out["answered"]); self.assertEqual(out["citations"], [])
    def test_no_hits_does_not_call_llm(self):
        llm = FakeLLM("x"); out = answer_question("q", [], self.by, llm)
        self.assertFalse(out["answered"]); self.assertEqual(llm.calls, [])
    def test_prompt_contains_only_excerpts(self):
        llm = FakeLLM("x [C1]."); answer_question("q?", self.hits("bail"), self.by, llm)
        user = llm.calls[0][-1]["content"]; self.assertIn("EXCERPTS:", user); self.assertIn("[C1]", user)

class StoreAndServiceTests(unittest.TestCase):
    def test_metadata_store(self):
        tmp = tempfile.mkdtemp(); os.environ["LEXANALYZE_DATA_DIR"] = tmp; os.environ["DATABASE_URL"] = ""
        st = MetadataStore(get_settings()); ch, _ = chunks_of()
        st.save_document("d1", "u1", "f.pdf", 2, False, len(ch), "hashing-512"); st.save_chunks("d1", ch)
        self.assertEqual(len(st.get_chunks("d1")), len(ch)); self.assertEqual(st.get_document("d1")["user_id"], "u1")
        st.log_qa("d1", "u1", "q", {"answer": "a", "grounded": True, "model": "m", "citations": []}); self.assertEqual(len(st.qa_history("d1")), 1)
        self.assertEqual(len(st.list_documents("u1")), 1); st.delete_document("d1"); self.assertIsNone(st.get_document("d1")); self.assertEqual(st.get_chunks("d1"), [])
    def test_service_end_to_end_authz_and_persistence(self):
        tmp = tempfile.mkdtemp(); llm = FakeLLM("The application was rejected because the co-accused's bail was rejected and affirmed by the Apex Court [C1].")
        svc = mk_service(tmp, llm); info = svc.index_pages("doc-1", PAGES, "j.pdf", "alice")
        self.assertGreater(info["chunks"], 0)
        out = svc.ask("doc-1", "Why was the bail application rejected?", "alice"); self.assertTrue(out["answered"]); self.assertTrue(out["retrieved"])
        with self.assertRaises(NotFound): svc.ask("doc-1", "q", "mallory")               # other user
        with self.assertRaises(NotFound): svc.ask("../../etc", "q", "alice")              # path traversal id
        with self.assertRaises(NotFound): svc.ask("missing", "q", "alice")
        with self.assertRaises(ValueError): svc.ask("doc-1", "   ", "alice")
        svc2 = mk_service(tmp, llm)                                                       # new process: index reloaded from disk
        self.assertTrue(svc2.ask("doc-1", "Why was the bail application rejected?", "alice")["answered"])
        self.assertEqual(len(svc2.get_chunks("doc-1", "alice")), info["chunks"])
        shutil.rmtree(Path(tmp) / "indexes" / "doc-1")                                    # ephemeral disk wiped: rebuild from stored chunks
        svc3 = mk_service(tmp, llm); self.assertTrue(svc3.ask("doc-1", "Why was the bail application rejected?", "alice")["answered"])
        self.assertTrue((Path(tmp) / "indexes" / "doc-1" / "vectors.npy").exists())
        svc2.delete("doc-1", "alice")
        with self.assertRaises(NotFound): svc2.ask("doc-1", "q", "alice")
        self.assertFalse((Path(tmp) / "indexes" / "doc-1").exists())

if __name__ == "__main__":
    unittest.main()
