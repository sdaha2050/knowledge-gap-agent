"""EvaluatorAgent - scores every answer (groundedness, relevance, citation, guardrail)."""
from __future__ import annotations

from ..evals import score_answer
from .base import BaseAgent, Blackboard


class EvaluatorAgent(BaseAgent):
    name = "EvaluatorAgent"
    next_agent = "GapDetectorAgent"

    async def run(self, bb: Blackboard):
        cited = [a for a, _ in bb.retrieved if a.id in bb.cited_ids]
        # Relevance: best retrieval cosine, rescaled (0.30 cosine ~= highly relevant).
        top_score = bb.retrieved[0][1] if bb.retrieved else 0.0
        relevance = 0.0 if bb.verdict == "block" else min(1.0, top_score / 0.30)
        ev = score_answer(answer=bb.answer, cited=cited, relevance=relevance, verdict=bb.verdict)
        bb.question.eval = ev
        status = "ok" if ev.overall >= 0.7 else "warn"
        memo = self.handoff(bb, f"Overall eval {ev.overall:.2f}. Check whether this is a knowledge gap.")
        return self.step(
            f"overall {ev.overall:.2f} (grounded {ev.groundedness:.2f}, relevance {ev.relevance:.2f})",
            status=status,
            eval=ev.model_dump(),
            message=memo,
        )
