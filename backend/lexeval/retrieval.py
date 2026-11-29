"""
Similar-case retrieval evaluation (leave-one-out over a real corpus) with pooled relevance judgments.

Step 1  build a pool for annotators:     python -m lexeval.retrieval pool  --corpus eval_data/corpus --out eval_out/pool.csv
Step 2  two annotators fill `grade` (0 = not similar, 1 = related, 2 = same core legal issue/provision) -> qrels.csv
Step 3  evaluate:                        python -m lexeval.retrieval eval  --corpus eval_data/corpus --qrels eval_data/qrels.csv --out eval_out
Corpus: one .txt per judgment (file stem = doc id). Every document is used as a query against all the others.
Methods: tfidf (what the app uses, minus the hand-set boost), tfidf_boost (app as shipped), bm25, dense (optional).
"""
from __future__ import annotations
import argparse, csv, math, re, sys
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List

import numpy as np

from . import metrics as M

def tok(t: str) -> List[str]: return re.findall(r"[a-z0-9]+", t.lower())

def load_corpus(d: str) -> Dict[str, str]:
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(Path(d).glob("*.txt"))}

def sims_tfidf(ids, texts, boost=False) -> np.ndarray:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    X = TfidfVectorizer(max_features=8000, ngram_range=(1, 2), min_df=1).fit_transform(texts)
    S = cosine_similarity(X)
    if boost:  # replicate the app's hand-set +0.25 PIL boost
        from app.pipeline_modules.similarity_engine import _PIL_BOOST_TERMS, _PIL_QUERY_TERMS, _PIL_BOOST_FACTOR
        is_q = [bool(_PIL_QUERY_TERMS.search(t[:5000])) for t in texts]
        is_c = [bool(_PIL_BOOST_TERMS.search(t)) for t in texts]
        for i in range(len(texts)):
            if is_q[i]:
                for j in range(len(texts)):
                    if is_c[j]: S[i, j] = min(1.0, S[i, j] + _PIL_BOOST_FACTOR)
    return S

def sims_bm25(ids, texts, k1=1.5, b=0.75) -> np.ndarray:
    docs = [tok(t) for t in texts]; N = len(docs); avgdl = sum(map(len, docs)) / N
    df = Counter(w for d in docs for w in set(d)); tfs = [Counter(d) for d in docs]
    idf = {w: math.log(1 + (N - n + 0.5) / (n + 0.5)) for w, n in df.items()}
    S = np.zeros((N, N))
    for i, q in enumerate(docs):
        qterms = Counter(q)
        for j in range(N):
            dl, s = len(docs[j]), 0.0
            for w, qc in qterms.items():
                f = tfs[j].get(w, 0)
                if f: s += idf[w] * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / avgdl))
            S[i, j] = s
    return S

def sims_dense(ids, texts, model_name: str) -> np.ndarray:
    from sentence_transformers import SentenceTransformer  # pip install sentence-transformers
    m = SentenceTransformer(model_name)
    E = m.encode([t[:6000] for t in texts], normalize_embeddings=True)
    return E @ E.T

def rank(S: np.ndarray, ids: List[str]) -> Dict[str, List[str]]:
    out = {}
    for i, q in enumerate(ids):
        order = [j for j in np.argsort(-S[i]) if j != i]  # leave-one-out
        out[q] = [ids[j] for j in order]
    return out

def metrics_for(rankings: Dict[str, List[str]], qrels: Dict[str, Dict[str, int]], ks=(1, 3, 5, 10)):
    per_q: Dict[str, Dict[str, float]] = {}
    for q, rel in qrels.items():
        if q not in rankings or not any(g > 0 for g in rel.values()): continue
        r = rankings[q]; total_rel = sum(g > 0 for g in rel.values()); m: Dict[str, float] = {}
        for k in ks:
            hits = sum(rel.get(d, 0) > 0 for d in r[:k])
            m[f"P@{k}"] = hits / k; m[f"R@{k}"] = hits / total_rel
            dcg = sum((2 ** rel.get(d, 0) - 1) / math.log2(i + 2) for i, d in enumerate(r[:k]))
            ideal = sorted(rel.values(), reverse=True)[:k]
            idcg = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
            m[f"nDCG@{k}"] = dcg / idcg if idcg else 0.0
        m["MRR"] = next((1 / (i + 1) for i, d in enumerate(r) if rel.get(d, 0) > 0), 0.0)
        per_q[q] = m
    return per_q

def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["pool", "eval"])
    ap.add_argument("--corpus", required=True); ap.add_argument("--qrels"); ap.add_argument("--out", default="eval_out")
    ap.add_argument("--pool-depth", type=int, default=10); ap.add_argument("--dense-model", default=None)
    a = ap.parse_args(); out = Path(a.out); out.mkdir(exist_ok=True, parents=True)
    corpus = load_corpus(a.corpus); ids = list(corpus); texts = [corpus[i] for i in ids]
    if len(ids) < 30: print(f"WARNING: only {len(ids)} documents; use >= 100 for meaningful retrieval results")
    methods: Dict[str, Callable[[], np.ndarray]] = {
        "tfidf": lambda: sims_tfidf(ids, texts), "tfidf_boost_app": lambda: sims_tfidf(ids, texts, True),
        "bm25": lambda: sims_bm25(ids, texts)}
    if a.dense_model: methods["dense:" + a.dense_model] = lambda: sims_dense(ids, texts, a.dense_model)
    rankings = {}
    for name, fn in methods.items():
        try: rankings[name] = rank(fn(), ids)
        except Exception as e: print(f"skip {name}: {e}")
    if a.mode == "pool":  # pooling = union of top-k from every method, so no method is favoured by the judgments
        rows = set()
        for r in rankings.values():
            for q, lst in r.items():
                for d in lst[:a.pool_depth]: rows.add((q, d))
        with open(out / "pool.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["query_id", "doc_id", "grade"]); [w.writerow([q, d, ""]) for q, d in sorted(rows)]
        print(f"wrote {len(rows)} pairs to annotate -> {out/'pool.csv'}"); return
    qrels: Dict[str, Dict[str, int]] = {}
    for r in csv.DictReader(open(a.qrels, encoding="utf-8")):
        if r["grade"].strip() != "": qrels.setdefault(r["query_id"], {})[r["doc_id"]] = int(r["grade"])
    lines = ["| Method | queries | P@5 | R@5 | R@10 | nDCG@10 | MRR |", "|---|---|---|---|---|---|---|"]
    for name, r in rankings.items():
        pq = metrics_for(r, qrels)
        if not pq: continue
        def cell(k): xs = [v[k] for v in pq.values()]; lo, hi = M.boot_ci(xs); return f"{M.mean(xs):.3f} [{lo:.3f}, {hi:.3f}]"
        lines.append(f"| {name} | {len(pq)} | {cell('P@5')} | {cell('R@5')} | {cell('R@10')} | {cell('nDCG@10')} | {cell('MRR')} |")
    (out / "retrieval_results.md").write_text("\n".join(lines) + "\n"); print("\n".join(lines))

if __name__ == "__main__":
    main()
