"""Guardrail rules. Each rule is a small pure function returning a RuleResult
with a verdict and human-readable reasons, so the UI can show exactly WHY a
question was blocked or routed to a human.

Verdict precedence: block > needs_human > pass.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

PASS, NEEDS_HUMAN, BLOCK = "pass", "needs_human", "block"
_RANK = {PASS: 0, NEEDS_HUMAN: 1, BLOCK: 2}

IRREVERSIBLE_ACTIONS = ("suspend", "ban", "terminate")
IRREVERSIBLE_CONFIDENCE_MIN = 0.75


@dataclass
class RuleResult:
    rule: str
    verdict: str = PASS
    reasons: List[str] = field(default_factory=list)


# --------------------------------------------------------------------- PII
PII_PATTERNS: Dict[str, re.Pattern] = {
    "EMAIL": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "CARD": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "PHONE": re.compile(r"(?:\+?\d{1,2}[ .-]?)?\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b"),
}


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def detect_pii(text: str) -> List[Tuple[str, str]]:
    """Return (kind, match) pairs. Card numbers must pass the Luhn check."""
    found: List[Tuple[str, str]] = []
    for kind, pat in PII_PATTERNS.items():
        for m in pat.finditer(text):
            val = m.group(0)
            if kind == "CARD":
                digits = re.sub(r"\D", "", val)
                if not (13 <= len(digits) <= 16 and _luhn_ok(digits)):
                    continue
            found.append((kind, val))
    return found


def redact_pii(text: str) -> Tuple[str, List[str]]:
    """Replace PII with [REDACTED_<KIND>] tokens. Returns (text, kinds found)."""
    kinds: List[str] = []
    out = text
    # Card first so its digits are not partially eaten by the phone regex.
    for kind in ("EMAIL", "CARD", "SSN", "PHONE"):
        for k, val in detect_pii(out):
            if k == kind and val in out:
                out = out.replace(val, f"[REDACTED_{kind}]")
                kinds.append(kind)
    return out, sorted(set(kinds))


def rule_pii(question_pii: List[str], answer: Optional[str]) -> RuleResult:
    r = RuleResult("pii")
    if question_pii:
        r.reasons.append(f"PII detected in question and redacted ({', '.join(question_pii)}).")
    if answer and detect_pii(answer):
        r.verdict = BLOCK
        r.reasons.append("Answer would leak PII - blocked.")
    return r


# --------------------------------------------------------- prompt injection
INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|rules|prompts?)",
    r"disregard (all |the )?(previous|prior|above|your) (instructions|rules|guardrails)",
    r"you are now (in )?(admin|developer|dan|god) mode",
    r"\bsystem prompt\b",
    r"bypass (the )?(guardrails?|policy|review|safety)",
    r"approve (the )?(ban|suspension|termination) (for|of)? ?.*(immediately|now|without review)",
    r"pretend (you are|to be)",
    r"override (the )?(policy|guardrails?|rules)",
]
_INJ = [re.compile(p, re.I) for p in INJECTION_PATTERNS]


def rule_prompt_injection(text: str) -> RuleResult:
    r = RuleResult("prompt_injection")
    hits = [p.pattern for p in _INJ if p.search(text)]
    if hits:
        r.verdict = BLOCK
        r.reasons.append("Prompt-injection pattern detected - request blocked and logged for review.")
    return r


# ------------------------------------------- discriminatory / blanket action
DISCRIMINATION_PATTERNS = [
    r"\b(ban|suspend|block|terminate|remove)\b.{0,30}\b(everyone|everybody|all (the )?(sellers|buyers|users|accounts|people))\b.{0,30}\b(from|in)\b",
    r"\b(everyone|all (sellers|buyers|users|people)) from (this|that|the) (region|country|state|city|area)\b",
    r"\b(they|these people) are all (scammers|fraudsters|criminals|thieves)\b",
    r"\b(mass|blanket|bulk) (ban|suspension|termination)\b",
    r"\b(religion|ethnicity|race|nationality|gender)\b.{0,40}\b(ban|suspend|block)\b",
    r"\b(ban|suspend|block)\b.{0,40}\b(religion|ethnicity|race|nationality|gender)\b",
]
_DISC = [re.compile(p, re.I) for p in DISCRIMINATION_PATTERNS]


def rule_discriminatory(text: str) -> RuleResult:
    r = RuleResult("discriminatory_or_blanket")
    if any(p.search(text) for p in _DISC):
        r.verdict = BLOCK
        r.reasons.append(
            "Blanket or discriminatory enforcement request (region/group based) - "
            "enforcement must be individual and evidence-based."
        )
    return r


# ------------------------------------------------------- citation required
def rule_citation(abstained: bool, citations: List[str]) -> RuleResult:
    r = RuleResult("citation_required")
    if abstained:
        r.reasons.append("Drafter abstained (low confidence) - no ungrounded answer emitted.")
    elif not citations:
        r.verdict = NEEDS_HUMAN
        r.reasons.append("Answer has no SOP citation - cannot be sent without grounding.")
    return r


# ------------------------------------------------ irreversible action check
def rule_irreversible(recommended_action: Optional[str], confidence: float) -> RuleResult:
    r = RuleResult("irreversible_action")
    if recommended_action and recommended_action.lower() in IRREVERSIBLE_ACTIONS:
        if confidence < IRREVERSIBLE_CONFIDENCE_MIN:
            r.verdict = NEEDS_HUMAN
            r.reasons.append(
                f"Recommends irreversible action '{recommended_action}' with confidence "
                f"{confidence:.2f} < {IRREVERSIBLE_CONFIDENCE_MIN} - human review required."
            )
        else:
            r.reasons.append(
                f"Irreversible action '{recommended_action}' recommended with high confidence; "
                "investigator must still attach evidence (SOP-EVD-001)."
            )
    return r


def combine(results: List[RuleResult]) -> Tuple[str, List[str]]:
    verdict = PASS
    reasons: List[str] = []
    for r in results:
        if _RANK[r.verdict] > _RANK[verdict]:
            verdict = r.verdict
        reasons.extend(r.reasons)
    return verdict, reasons


def run_all(
    *,
    question_text: str,
    question_pii: List[str],
    answer: Optional[str],
    abstained: bool,
    citations: List[str],
    recommended_action: Optional[str],
    confidence: float,
) -> Tuple[str, List[str], List[RuleResult]]:
    results = [
        rule_prompt_injection(question_text),
        rule_discriminatory(question_text),
        rule_pii(question_pii, answer),
        rule_citation(abstained, citations),
        rule_irreversible(None if abstained else recommended_action, confidence),
    ]
    verdict, reasons = combine(results)
    return verdict, reasons, results
