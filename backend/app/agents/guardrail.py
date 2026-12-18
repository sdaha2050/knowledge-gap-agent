"""GuardrailAgent - final safety gate before an answer reaches an investigator.

Rules live in app/guardrails.py (PII, citation required, irreversible action
with low confidence, prompt injection, discriminatory / blanket enforcement).
"""
from __future__ import annotations

from .. import guardrails as G
from ..models import GuardrailResult
from .base import BaseAgent, Blackboard


class GuardrailAgent(BaseAgent):
    name = "GuardrailAgent"
    next_agent = "EvaluatorAgent"

    async def run(self, bb: Blackboard):
        # Injection / discrimination are checked on the ORIGINAL text (redaction
        # must not hide an attack), PII leaks are checked on the draft answer.
        verdict, reasons, results = G.run_all(
            question_text=bb.raw_text,
            question_pii=bb.pii_kinds,
            answer=bb.answer,
            abstained=bb.abstained,
            citations=bb.cited_ids,
            recommended_action=bb.recommended_action,
            confidence=bb.confidence,
        )
        bb.verdict, bb.reasons = verdict, reasons
        bb.question.guardrail = GuardrailResult(verdict=verdict, reasons=reasons)

        if verdict == G.BLOCK:
            bb.answer = (
                "Blocked by guardrails: " + " ".join(r for r in reasons if "PII detected" not in r)
                + " No enforcement guidance was generated. If this is a real case, file it with full evidence."
            )
            bb.cited_ids, bb.recommended_action = [], None
            bb.question.citations = []
            status, summary = "blocked", "BLOCK - " + "; ".join(r.rule for r in results if r.verdict == G.BLOCK)
        elif verdict == G.NEEDS_HUMAN:
            bb.answer = "[DRAFT - pending human review] " + (bb.answer or "")
            status, summary = "warn", "NEEDS HUMAN - " + "; ".join(r.rule for r in results if r.verdict == G.NEEDS_HUMAN)
        else:
            status, summary = ("warn" if bb.pii_kinds else "ok"), "PASS - 5/5 rules passed"

        memo = self.handoff(bb, f"Verdict {verdict}. {len(reasons)} reason(s) recorded.")
        return self.step(
            summary,
            status=status,
            verdict=verdict,
            rules={r.rule: r.verdict for r in results},
            reasons=reasons,
            message=memo,
        )
