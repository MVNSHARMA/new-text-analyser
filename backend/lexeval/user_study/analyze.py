"""
Analyse the within-subjects comprehension study.
  results.csv : participant,condition,score,time_s       condition in {raw, tool}; score = correct answers (0-5)
  sus.csv     : participant,q1..q10                      1-5 Likert, answered after the tool condition
python -m lexeval.user_study.analyze --results results.csv --sus sus.csv
"""
import argparse, csv, math, statistics as st

def sus_score(q):  # Brooke (1996): odd items (x-1), even items (5-x), sum * 2.5
    return 2.5 * sum((v - 1) if i % 2 == 0 else (5 - v) for i, v in enumerate(q))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--results", required=True); ap.add_argument("--sus"); a = ap.parse_args()
    by = {}
    for r in csv.DictReader(open(a.results)): by.setdefault(r["participant"], {})[r["condition"]] = (float(r["score"]), float(r["time_s"]))
    P = [p for p, d in by.items() if {"raw", "tool"} <= set(d)]
    print(f"participants with both conditions: {len(P)}")
    for i, name in enumerate(("score", "time_s")):
        x = [by[p]["raw"][i] for p in P]; y = [by[p]["tool"][i] for p in P]; d = [b - a_ for a_, b in zip(x, y)]
        sd = st.stdev(d) if len(d) > 1 else float("nan")
        print(f"{name}: raw mean={st.mean(x):.2f}  tool mean={st.mean(y):.2f}  mean diff={st.mean(d):.2f}  Cohen dz={st.mean(d) / sd if sd else float('nan'):.2f}")
        try:
            from scipy.stats import wilcoxon; print("   Wilcoxon signed-rank p =", wilcoxon(x, y).pvalue)
        except Exception as e: print("   (install scipy for the Wilcoxon test)", e)
    if a.sus:
        scores = [sus_score([float(r[f"q{i}"]) for i in range(1, 11)]) for r in csv.DictReader(open(a.sus))]
        print(f"SUS: n={len(scores)} mean={st.mean(scores):.1f} sd={st.stdev(scores) if len(scores) > 1 else float('nan'):.1f} (68 = commonly cited average)")
if __name__ == "__main__":
    main()
