"""ClassifierAgent - assigns one of the 6 categories and an urgency level.

Keyword scoring keeps it deterministic and explainable; it is easy to swap for
an LLM or a trained classifier later without touching the other agents.
"""
from __future__ import annotations

import re
from typing import Dict, List

from .base import BaseAgent, Blackboard

CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "enforcement_action": [r"\bwarn", r"\bsuspend", r"\bban\b", r"terminat", r"penalt", r"strike",
                           r"repeat offender", r"what action", r"deactivat", r"remove (the )?listing"],
    "abuse_detection": [r"look(s)? (like|abusive|suspicious)", r"abus", r"manipulat", r"suspicious",
                        r"pattern", r"indicator", r"\bbot", r"incentiv", r"evasion", r"linked", r"harass",
                        r"laundering", r"colluding|collusion"],
    "sop_lookup": [r"which sop", r"what sop", r"which policy", r"sop (applies|covers)", r"process",
                   r"procedure", r"prohibited", r"restricted", r"guidance", r"steps"],
    "evidence_threshold": [r"evidence", r"enough", r"proof", r"threshold", r"how (much|many)",
                           r"screenshot", r"document(ation|ed)"],
    "escalation_path": [r"escalat", r"\blegal\b", r"law enforcement", r"who (handles|decides|do i)",
                        r"appeal", r"reinstat", r"route", r"\bsue\b", r"tax team"],
    "policy_ambiguity": [r"unclear", r"ambigu", r"gray area|grey area", r"conflict", r"precedence",
                         r"edge case", r"in scope", r"is it a violation", r"do we (have|enforce)"],
}

HIGH_URGENCY = [r"urgent", r"threat", r"violence", r"physical harm", r"child", r"law enforcement",
                r"account takeover", r"stolen", r"immediately", r"lawsuit|\bsue\b", r"recall"]
MED_URGENCY = [r"\bsuspend", r"\bban\b", r"refund", r"counterfeit", r"laundering", r"fraud", r"legal"]


class ClassifierAgent(BaseAgent):
    name = "ClassifierAgent"
    next_agent = "RetrieverAgent"

    async def run(self, bb: Blackboard):
        low = bb.clean_text.lower()
        scores = {
            cat: sum(1 for p in pats if re.search(p, low)) for cat, pats in CATEGORY_KEYWORDS.items()
        }
        best = max(scores, key=lambda c: scores[c])
        category = best if scores[best] > 0 else "sop_lookup"
        # Explicit "which SOP" questions are look-ups even if they mention abuse words.
        if re.search(r"which (sop|policy)|what sop|sop (applies|covers)", low) and scores["sop_lookup"] >= scores[category] - 1:
            category = "sop_lookup"

        if any(re.search(p, low) for p in HIGH_URGENCY):
            urgency = "high"
        elif any(re.search(p, low) for p in MED_URGENCY):
            urgency = "med"
        else:
            urgency = "low"

        bb.category, bb.urgency = category, urgency
        bb.question.category, bb.question.urgency = category, urgency
        memo = self.handoff(bb, f"Category={category}, urgency={urgency}. Please retrieve matching SOPs.")
        return self.step(f"{category} / urgency {urgency}", scores=scores, message=memo)
