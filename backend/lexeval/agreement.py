"""Inter-annotator agreement (Cohen's kappa; quadratic-weighted for ordinal grades).
python -m lexeval.agreement a.csv b.csv --key query_id,doc_id --col grade"""
import argparse, csv
from collections import Counter

def kappa(x, y, weighted=False):
    labs = sorted(set(x) | set(y)); n = len(x); idx = {l: i for i, l in enumerate(labs)}; k = len(labs)
    obs = [[0] * k for _ in range(k)]
    for a, b in zip(x, y): obs[idx[a]][idx[b]] += 1
    cx, cy = Counter(x), Counter(y); num = den = 0.0
    for i, la in enumerate(labs):
        for j, lb in enumerate(labs):
            w = ((i - j) ** 2 / max(1, (k - 1) ** 2)) if weighted else float(i != j)
            num += w * obs[i][j] / n; den += w * cx[la] * cy[lb] / n ** 2
    return 1 - num / den if den else 1.0

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("a"); ap.add_argument("b")
    ap.add_argument("--key", default="query_id,doc_id"); ap.add_argument("--col", default="grade"); g = ap.parse_args()
    keys = g.key.split(",")
    load = lambda p: {tuple(r[k] for k in keys): r[g.col].strip() for r in csv.DictReader(open(p, encoding="utf-8-sig")) if r[g.col].strip() != ""}
    A, B = load(g.a), load(g.b); common = sorted(set(A) & set(B)); x = [A[c] for c in common]; y = [B[c] for c in common]
    print(f"items rated by both: {len(common)}; raw agreement {sum(i == j for i, j in zip(x, y)) / len(x):.3f}")
    print(f"Cohen's kappa {kappa(x, y):.3f}; quadratic-weighted {kappa(x, y, True):.3f}")
if __name__ == "__main__":
    main()
