"""
Independent re-run of the similar-case retrieval test using the project's own similarity engine,
plus two baselines on the SAME 21 cases and 60 queries (TF-IDF without the PIL boost; BM25).
Usage (from backend/):  python retrieval_recheck.py  <queries_relevance.json>
All numbers printed here are computed, not typed in. Metrics are defined for a top-3 list:
  Hit@1  = share of queries whose FIRST result is a labelled-relevant case
  Hit@3  = share of queries with at least one labelled-relevant case in the top 3 (this is NOT precision@3)
  MRR@3  = mean of 1/rank of the first relevant case within the top 3 (0 if none)
  nDCG@3 = binary-relevance nDCG for the first relevant case within the top 3 (valid when ~1 relevant case per query)
"""
import json, math, random, re, sys, os, collections
import numpy as np
sys.path.insert(0, os.getcwd())
from app.pipeline_modules import similarity_engine as SE
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

qs = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "queries_relevance.json", encoding="utf-8"))
cases, vec, mat = SE._load_corpus()
titles = [c["title"] for c in cases]
norm = lambda s: re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()
def is_rel(title, q):
    nt = norm(title); return any(norm(r) in nt or nt in norm(r) for r in q["relevant"])

def tok(t): return re.findall(r"[a-z0-9]+", t.lower())
combined = [" ".join(filter(None, [c.get("text", ""), c.get("issue", ""), c.get("judgment_summary", "")])) for c in cases]
docs = [tok(t) for t in combined]; N = len(docs); avgdl = sum(map(len, docs)) / N
df = collections.Counter(w for d in docs for w in set(d)); tfs = [collections.Counter(d) for d in docs]
idf = {w: math.log(1 + (N - n + 0.5) / (n + 0.5)) for w, n in df.items()}
def bm25_scores(q, k1=1.5, b=0.75):
    out = []
    for j in range(N):
        s = 0.0
        for w in set(tok(q)):
            f = tfs[j].get(w, 0)
            if f: s += idf.get(w, 0) * f * (k1 + 1) / (f + k1 * (1 - b + b * len(docs[j]) / avgdl))
        out.append(s)
    return np.array(out)

def rank_titles(scores):
    seen, out = set(), []
    for i in np.argsort(-scores, kind="stable"):
        t = titles[i]
        if t not in seen: seen.add(t); out.append(t)
    return out[:3]

methods = {
  "TF-IDF + PIL boost (as shipped)": lambda q: [r.title for r in SE.find_similar_cases(q["query"], top_k=3)],
  "TF-IDF, no boost":                lambda q: rank_titles(cosine_similarity(vec.transform([q["query"]]), mat)[0]),
  "BM25":                            lambda q: rank_titles(bm25_scores(q["query"])),
}
# --- new RAG-layer search (dense + BM25 fused with RRF). Uses the embedder selected by EMBEDDING_BACKEND.
try:
    from app.rag.case_search import rank_cases
    from app.rag.embeddings import get_embedder
    from app.rag.config import get_settings
    _emb = get_embedder(get_settings().embedding_backend, get_settings().embedding_model)
    print("RAG embedder in use:", _emb.name, "(hashing-* means lexical fallback, not semantic)")
    for _mode, _label in (("hybrid", "Hybrid dense+BM25 (new)"), ("dense", "Dense only (new)")):
        methods[f"{_label} [{_emb.name}]"] = (lambda mode: (lambda q: [r["title"] for r in rank_cases(q["query"], "", 3, mode)]))(_mode)
except Exception as _exc:
    print("RAG methods skipped:", _exc)
def boot(xs, n=2000, seed=0):
    rng = random.Random(seed); m = len(xs)
    ms = sorted(sum(xs[rng.randrange(m)] for _ in range(m)) / m for _ in range(n)); return ms[int(.025 * n)], ms[int(.975 * n) - 1]

results = {}
for name, fn in methods.items():
    ranks = []
    for q in qs:
        r = fn(q); ranks.append(next((i + 1 for i, t in enumerate(r) if is_rel(t, q)), 0))
    def agg(idx):
        rk = [ranks[i] for i in idx]; n = len(rk)
        h1 = [1.0 if x == 1 else 0.0 for x in rk]; h3 = [1.0 if x else 0.0 for x in rk]
        rr = [1 / x if x else 0.0 for x in rk]; nd = [1 / math.log2(x + 1) if x else 0.0 for x in rk]
        f = lambda v: (sum(v) / n, *boot(v))
        return {"n": n, "hit1": f(h1), "hit3": f(h3), "mrr3": f(rr), "ndcg3": f(nd)}
    allq = list(range(len(qs))); pil = [i for i, q in enumerate(qs) if q["is_pil"]]; non = [i for i, q in enumerate(qs) if not q["is_pil"]]
    results[name] = {"all": agg(allq), "pil_queries": agg(pil), "non_pil_queries": agg(non), "ranks": ranks}

# query/case overlap diagnostic: how lexically close is each query to its labelled case?
def jacc(a, b): a, b = set(tok(a)), set(tok(b)); return len(a & b) / max(1, len(a | b))
ov = []
for q in qs:
    for i, t in enumerate(titles):
        if is_rel(t, q): ov.append(jacc(q["query"], combined[i])); break
results["_diagnostic_mean_query_to_relevant_case_token_jaccard"] = sum(ov) / len(ov)
json.dump(results, open("retrieval_recheck_results.json", "w"), indent=1)

fmt = lambda t: f"{t[0]*100:5.1f}% [{t[1]*100:4.1f}, {t[2]*100:4.1f}]"
print(f"{len(qs)} queries ({sum(q['is_pil'] for q in qs)} PIL/constitutional), {len(cases)} cases\n")
for name in methods:
    for sub in ("all", "pil_queries", "non_pil_queries"):
        r = results[name][sub]
        print(f"{name:34s} {sub:16s} n={r['n']:2d}  Hit@1 {fmt(r['hit1'])}  Hit@3 {fmt(r['hit3'])}  MRR@3 {r['mrr3'][0]:.3f}  nDCG@3 {r['ndcg3'][0]:.3f}")
print("\nmean token-Jaccard(query, its relevant case):", round(results["_diagnostic_mean_query_to_relevant_case_token_jaccard"], 3))
