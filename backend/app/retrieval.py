"""TF-IDF retrieval over the SOP knowledge base (the "R" in RAG).

Re-indexing is cheap (milliseconds for a few dozen articles), so we simply
refit the vectorizer whenever the KB changes - this is what makes the
"continuous learning" loop instant in the demo.
"""
from __future__ import annotations

from typing import List, Tuple

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from .models import KBArticle
from .text import analyzer


class KBIndex:
    def __init__(self) -> None:
        self.articles: List[KBArticle] = []
        self._vec: TfidfVectorizer | None = None
        self._matrix = None

    def build(self, articles: List[KBArticle]) -> None:
        self.articles = list(articles)
        if not self.articles:
            self._vec, self._matrix = None, None
            return
        # Title is repeated to give it extra weight.
        docs = [f"{a.title} {a.title} {a.body}" for a in self.articles]
        self._vec = TfidfVectorizer(analyzer=analyzer, sublinear_tf=True)
        self._matrix = self._vec.fit_transform(docs)

    def search(self, query: str, k: int = 3) -> List[Tuple[KBArticle, float]]:
        if self._vec is None:
            return []
        q = self._vec.transform([query])
        sims = linear_kernel(q, self._matrix).ravel()
        order = sims.argsort()[::-1][:k]
        return [(self.articles[i], float(sims[i])) for i in order if sims[i] > 0]

    def similarity(self, a: str, b: str) -> float:
        if self._vec is None:
            return 0.0
        m = self._vec.transform([a, b])
        return float(linear_kernel(m[0], m[1])[0, 0])
