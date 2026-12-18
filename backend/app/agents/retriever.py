"""RetrieverAgent - RAG retrieval: top-k SOP articles by TF-IDF cosine."""
from __future__ import annotations

from .base import BaseAgent, Blackboard

TOP_K = 3


class RetrieverAgent(BaseAgent):
    name = "RetrieverAgent"
    next_agent = "DrafterAgent"

    async def run(self, bb: Blackboard):
        hits = bb.store.index.search(bb.clean_text, k=TOP_K)
        bb.retrieved = hits
        top = [{"id": a.id, "title": a.title, "score": round(s, 3), "source": a.source} for a, s in hits]
        if not hits:
            memo = self.handoff(bb, "No SOP matched at all - expect a knowledge gap.")
            return self.step("No matching SOP articles", status="warn", hits=top, message=memo)
        best_a, best_s = hits[0]
        memo = self.handoff(bb, f"Best match {best_a.id} (score {best_s:.2f}); passing top {len(hits)}.")
        status = "ok" if best_s >= 0.12 else "warn"
        return self.step(
            f"Top match {best_a.id} '{best_a.title}' ({best_s:.2f}) of {len(bb.store.kb)} articles",
            status=status,
            hits=top,
            kb_size=len(bb.store.kb),
            message=memo,
        )
