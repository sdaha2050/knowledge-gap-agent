"""IntakeAgent - normalizes the question, redacts PII, extracts entities."""
from __future__ import annotations

import re

from ..guardrails import redact_pii
from .base import BaseAgent, Blackboard

ACTION_WORDS = ["warn", "suspend", "ban", "terminate", "remove", "reinstate", "escalate", "lock", "refund", "appeal"]
POLICY_AREAS = {
    "counterfeit": ["counterfeit", "replica", "fake brand", "knockoff", "test buy"],
    "reviews": ["review", "5-star", "rating", "feedback"],
    "refunds": ["refund", "return", "chargeback", "wardrob", "not received"],
    "account_takeover": ["account takeover", "ato", "password", "new device", "login"],
    "identity": ["identity", "documents", "verification", "kyc"],
    "linked_accounts": ["linked", "same bank", "device fingerprint", "ban evasion", "same address"],
    "prohibited_items": ["prohibited", "restricted", "recall", "weapon", "lock pick"],
    "legal": ["legal", "lawsuit", "sue", "law enforcement", "subpoena", "counsel"],
    "messaging": ["message", "harass", "slur", "threat", "abusive"],
}


class IntakeAgent(BaseAgent):
    name = "IntakeAgent"
    next_agent = "ClassifierAgent"

    async def run(self, bb: Blackboard) -> object:
        text = re.sub(r"\s+", " ", bb.raw_text).strip()
        redacted, kinds = redact_pii(text)
        bb.clean_text = redacted
        bb.pii_kinds = kinds
        bb.question.text = redacted  # only the redacted text is ever stored/shown

        low = redacted.lower()
        actions = [a for a in ACTION_WORDS if re.search(rf"\b{a}", low)]
        areas = [area for area, kws in POLICY_AREAS.items() if any(k in low for k in kws)]
        bb.entities = {"actions": actions, "policy_areas": areas}

        memo = self.handoff(
            bb,
            f"Cleaned question ({len(redacted)} chars). Actions mentioned: {actions or 'none'}; "
            f"policy areas: {areas or 'unknown'}.",
        )
        if kinds:
            return self.step(
                f"Redacted PII ({', '.join(kinds)}); extracted {len(actions)} action word(s)",
                status="warn",
                pii=kinds,
                entities=bb.entities,
                message=memo,
            )
        return self.step(
            f"Normalized text; actions={actions or '-'}; areas={areas or '-'}",
            entities=bb.entities,
            message=memo,
        )
