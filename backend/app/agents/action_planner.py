"""ActionPlannerAgent - the last pipeline step: turns the result into an Action Verdict
(verdict + "do this now" steps + don'ts + rationale) and runs automated QC.

Logic lives in app/action_planner.py (plan) and app/qc.py (checks).
"""
from __future__ import annotations

from .. import action_planner as AP
from .. import qc as QC
from .base import BaseAgent, Blackboard


def final_status(bb: Blackboard) -> str:
    if bb.verdict == "block":
        return "blocked"
    if bb.verdict == "needs_human":
        return "needs_human"
    if bb.is_gap:
        return "gap"
    return "answered"


class ActionPlannerAgent(BaseAgent):
    name = "ActionPlannerAgent"
    next_agent = "Orchestrator"

    async def run(self, bb: Blackboard):
        q = bb.question
        status = final_status(bb)
        cited = [a for a, _ in bb.retrieved if a.id in bb.cited_ids]
        plan = AP.build_plan(
            status=status, question_text=bb.clean_text or q.text, case_id=q.case_id, urgency=bb.urgency,
            recommended_action=bb.recommended_action if status != "blocked" else None,
            cited=cited, closest=bb.retrieved[0][0] if bb.retrieved else None,
            confidence=bb.confidence, guardrail_reasons=bb.reasons, cluster=bb.cluster,
        )
        q.action_plan = plan
        # QC needs the final fields the orchestrator will publish.
        snapshot = q.model_copy(update={
            "status": status, "answer": bb.answer,
            "confidence": round(bb.confidence, 3) if bb.verdict != "block" else 0.0,
        })
        q.qc = QC.run_checks(snapshot, bb.recommended_action)
        passed = sum(1 for c in q.qc.checks if c.passed)
        memo = self.handoff(bb, f"Verdict {plan.headline}; {len(plan.steps)} steps; QC {q.qc.status.upper()}.")
        return self.step(
            f"{plan.headline} · {len(plan.steps)} steps · QC {q.qc.status.upper()} {passed}/{len(q.qc.checks)}",
            status="ok" if q.qc.status == "pass" and status == "answered" else "warn",
            verdict=plan.verdict, severity=plan.severity, qc=q.qc.status, message=memo,
        )
