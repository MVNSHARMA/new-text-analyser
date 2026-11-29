"""Small dependency-free BM25 (Robertson & Zaragoza 2009), k1=1.5, b=0.75."""
from __future__ import annotations
import math
from collections import Counter
from typing import List, Tuple
from .embeddings import tokenize

class BM25:
    def __init__(self, texts: List[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = [tokenize(t) for t in texts]; self.N = len(self.docs)
        self.avgdl = (sum(map(len, self.docs)) / self.N) if self.N else 0.0
        df = Counter(w for d in self.docs for w in set(d))
        self.idf = {w: math.log(1 + (self.N - n + 0.5) / (n + 0.5)) for w, n in df.items()}
        self.tf = [Counter(d) for d in self.docs]
    def scores(self, query: str) -> List[float]:
        q = set(tokenize(query)); out = []
        for j in range(self.N):
            dl, s = len(self.docs[j]), 0.0
            for w in q:
                f = self.tf[j].get(w, 0)
                if f: s += self.idf.get(w, 0.0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1)))
            out.append(s)
        return out
    def search(self, query: str, k: int) -> List[Tuple[int, float]]:
        sc = self.scores(query); order = sorted(range(self.N), key=lambda i: -sc[i])[:k]
        return [(i, sc[i]) for i in order if sc[i] > 0]
