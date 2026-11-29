"""
Evaluate the RAG layer on YOUR documents.

  python -m lexeval.rag_eval --docs eval_data/docs --qa eval_data/qa_gold.json --out eval_out_rag
        [--chunkers semantic,fixed1000] [--k 5] [--llm]      (--llm needs GROQ_API_KEY and makes real model calls)

qa_gold.json = list of
  {"doc_id": "doc_1", "question": "...", "answerable": true,
   "evidence": ["exact sentence/phrase copied from the document that answers it"],   # required when answerable
   "answer_keywords": ["rejected", "bail"]}                                        # optional, crude automatic correctness proxy
  and for questions the document does NOT answer:  {"doc_id": "doc_1", "question": "...", "answerable": false}

Retrieval (no LLM, free): for each answerable question the 'relevant' chunks are those that OVERLAP the evidence span.
  Hit@k, MRR for bm25 / dense / hybrid, for each chunker. The `fixed1000` chunker (plain 1000-character windows) is the
  ablation that shows whether semantic chunking helps.
Answering (--llm): answered-rate on answerable questions, refusal-rate on unanswerable ones, share of answers whose
  sentences are all cited and lexically supported (`grounded`), citation precision (cited chunks that overlap the evidence),
  and keyword correctness. These are proxies; use the blinded human rating sheet for correctness claims.
"""
from __future__ import annotations
import argparse, csv, json, os, random, re, sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.rag.chunker import Chunk, chunk_pages, join_pages
from app.rag.embeddings import get_embedder
from app.rag.qa import answer_question
from app.rag.retriever import HybridRetriever
from . import metrics as M

def _norm_ws(s: str) -> str: return re.sub(r"\s+", " ", s).strip().lower()

def fixed_chunks(pages: List[str], size: int = 1000) -> List[Chunk]:
    doc, starts = join_pages(pages); out = []
    import bisect
    for i in range(0, len(doc), size):
        t = doc[i:i + size].strip()
        if t: out.append(Chunk(f"c{len(out)+1:04d}", len(out), t, i, min(len(doc), i + size), max(1, bisect.bisect_right(starts, i)), max(1, bisect.bisect_right(starts, min(len(doc), i + size) - 1))))
    return out

def evidence_span(doc: str, evidence: str) -> Optional[tuple]:
    """Locate evidence in the document ignoring whitespace differences; returns (start, end) char offsets."""
    pat = r"\s+".join(re.escape(w) for w in evidence.split())
    m = re.search(pat, doc, re.IGNORECASE)
    return (m.start(), m.end()) if m else None

def load_pages(path: Path) -> List[str]:
    if path.suffix.lower() == ".txt": return [path.read_text(encoding="utf-8")]
    from app.pipeline import _extract_pages_and_meta
    from app.pipeline_modules.preprocessing import clean_pages
    pages, *_ = _extract_pages_and_meta(path.read_bytes()); return clean_pages(pages)

def run_rag_eval(docs: Dict[str, List[str]], qa: List[Dict[str, Any]], embedder, chunkers=("semantic", "fixed1000"), k: int = 5,
                 llm=None, vector_backend: str = "numpy") -> Dict[str, Any]:
    res: Dict[str, Any] = {"retrieval": {}, "answering": {}, "skipped_no_evidence": []}
    modes = ("bm25", "dense", "hybrid")
    for ck in chunkers:
        per_mode = {m: {"hit1": [], "hit3": [], "hitk": [], "rr": []} for m in modes}
        n_chunks = 0; ans_stats = {"answerable": 0, "answered": 0, "unanswerable": 0, "refused": 0, "grounded": 0, "cit_prec": [], "kw": []}
        rows = []
        for doc_id, pages in docs.items():
            chunks = chunk_pages(pages) if ck == "semantic" else fixed_chunks(pages, int(ck.replace("fixed", "") or 1000))
            if not chunks: continue
            n_chunks += len(chunks); doc, _ = join_pages(pages)
            retr = HybridRetriever([c.chunk_id for c in chunks], [c.text for c in chunks], embedder, vector_backend=vector_backend)
            by_id = {c.chunk_id: c for c in chunks}
            for q in [x for x in qa if x["doc_id"] == doc_id]:
                relevant: set = set()
                if q.get("answerable", True):
                    for ev in q.get("evidence", []):
                        sp = evidence_span(doc, ev)
                        if sp is None:
                            rec = {"doc_id": doc_id, "question": q["question"], "evidence": ev[:60]}
                            if rec not in res["skipped_no_evidence"]: res["skipped_no_evidence"].append(rec)
                            continue
                        relevant |= {c.chunk_id for c in chunks if c.char_start < sp[1] and c.char_end > sp[0]}
                    if relevant:
                        for m in modes:
                            ids = [h.id for h in retr.search(q["question"], k, m)]
                            rk = next((i + 1 for i, x in enumerate(ids) if x in relevant), 0)
                            per_mode[m]["hit1"].append(float(rk == 1)); per_mode[m]["hit3"].append(float(0 < rk <= 3))
                            per_mode[m]["hitk"].append(float(rk > 0)); per_mode[m]["rr"].append(1 / rk if rk else 0.0)
                if llm is not None:
                    hits = retr.search(q["question"], k, "hybrid"); out = answer_question(q["question"], hits, by_id, llm)
                    if q.get("answerable", True) and relevant:
                        ans_stats["answerable"] += 1; ans_stats["answered"] += int(out["answered"])
                        if out["answered"]:
                            ans_stats["grounded"] += int(out["grounded"])
                            cited = [c["chunk_id"] for c in out["citations"]]
                            if cited: ans_stats["cit_prec"].append(sum(c in relevant for c in cited) / len(cited))
                            kws = [w.lower() for w in q.get("answer_keywords", [])]
                            if kws: ans_stats["kw"].append(float(all(w in out["answer"].lower() for w in kws)))
                    elif not q.get("answerable", True):
                        ans_stats["unanswerable"] += 1; ans_stats["refused"] += int(not out["answered"])
                    rows.append({"doc_id": doc_id, "question": q["question"], "answerable": q.get("answerable", True), "answer": out["answer"], "grounded": out["grounded"], "model": out.get("model")})
        res["retrieval"][ck] = {"n_chunks": n_chunks, **{m: {"n_questions": len(v["hit1"]), **{key: (M.mean(vals), *M.boot_ci(vals)) if vals else None for key, vals in v.items()}} for m, v in per_mode.items()}}
        if llm is not None:
            a = ans_stats
            res["answering"][ck] = {"answerable_q": a["answerable"], "answered_rate": a["answered"] / a["answerable"] if a["answerable"] else None,
                "unanswerable_q": a["unanswerable"], "correct_refusal_rate": a["refused"] / a["unanswerable"] if a["unanswerable"] else None,
                "grounded_rate": a["grounded"] / a["answered"] if a["answered"] else None,
                "citation_precision": M.mean(a["cit_prec"]) if a["cit_prec"] else None, "keyword_correctness": M.mean(a["kw"]) if a["kw"] else None, "rows": rows}
    return res

def markdown(res: Dict[str, Any], embedder_name: str) -> str:
    L = [f"# RAG evaluation (embedder: `{embedder_name}`)\n", "## Retrieval of the evidence chunk (mean [95% bootstrap CI]; n = questions with located evidence)\n",
         "| Chunker | Mode | n | Hit@1 | Hit@3 | Hit@k | MRR |", "|---|---|---|---|---|---|---|"]
    f = lambda t: "-" if not t else f"{t[0]:.3f} [{t[1]:.3f}, {t[2]:.3f}]"
    for ck, r in res["retrieval"].items():
        for m in ("bm25", "dense", "hybrid"):
            x = r[m]; L.append(f"| {ck} ({r['n_chunks']} chunks) | {m} | {x['n_questions']} | {f(x['hit1'])} | {f(x['hit3'])} | {f(x['hitk'])} | {f(x['rr'])} |")
    if res["skipped_no_evidence"]: L.append(f"\n{len(res['skipped_no_evidence'])} evidence strings were not found in the document text and were skipped (check spelling/whitespace).")
    for ck, a in res.get("answering", {}).items():
        L += [f"\n## Answering with the LLM ({ck})", f"- answered rate on answerable questions: {a['answered_rate']}", f"- correct refusal rate on unanswerable questions: {a['correct_refusal_rate']}",
              f"- grounded rate (all sentences cited and lexically supported): {a['grounded_rate']}", f"- citation precision: {a['citation_precision']}", f"- keyword correctness (proxy): {a['keyword_correctness']}"]
    return "\n".join(L) + "\n"

def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--docs", required=True); ap.add_argument("--qa", required=True)
    ap.add_argument("--out", default="eval_out_rag"); ap.add_argument("--chunkers", default="semantic,fixed1000")
    ap.add_argument("--k", type=int, default=5); ap.add_argument("--llm", action="store_true")
    ap.add_argument("--embedding-backend", default=os.environ.get("EMBEDDING_BACKEND", "auto"))
    a = ap.parse_args()
    qa = json.load(open(a.qa, encoding="utf-8")); qa = [q for q in qa if not str(q.get("doc_id", "")).startswith("EXAMPLE")]
    docs = {}
    for d in sorted({q["doc_id"] for q in qa}):
        p = next((x for x in (Path(a.docs) / f"{d}.pdf", Path(a.docs) / f"{d}.txt") if x.exists()), None)
        if p is None: sys.exit(f"missing document file for {d}")
        docs[d] = load_pages(p)
    emb = get_embedder(a.embedding_backend)
    if emb.name.startswith("hashing"): print("NOTE: using the lexical HashingEmbedder; install requirements-rag.txt for semantic embeddings. Dense results are then NOT semantic.")
    llm = None
    if a.llm:
        from app.rag.llm import GroqLLM; llm = GroqLLM()
    res = run_rag_eval(docs, qa, emb, tuple(a.chunkers.split(",")), a.k, llm)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / "rag_results.md").write_text(markdown(res, emb.name), encoding="utf-8")
    json.dump(res, open(out / "rag_results.json", "w"), indent=1, default=str)
    print(markdown(res, emb.name))

if __name__ == "__main__":
    main()
