"""ActionPlanner - turns a pipeline result into an *Action Verdict*.

Investigators should never have to read prose to know what to do. For every
question we build a deterministic `ActionPlan`:

    verdict   warn | suspend | ban | remove_listing | escalate | investigate |
              hold_no_sop | human_review | blocked | no_action
    headline  mono-caps verb phrase ("WARN SELLER", "HOLD - NO SOP YET" ...)
    steps     3-5 imperative "do this now" steps (concrete SOP sentences first)
    dont      1-2 guard lines against the risky action
    rationale 1-2 sentences citing SOP ids

Inputs: final status (answered / needs_human / gap / blocked), the Drafter's
recommended action, the cited SOP text, guardrail reasons and - for knowledge
gaps - the cluster owner + SLA from owners.py.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import List, Optional, Tuple

from . import clock
from .agents.drafter import TRIGGER_MARKER
from .models import ActionPlan, GapCluster, KBArticle, PlanOwner
from .text import content_tokens

# recommended_action (from DrafterAgent.extract_action) -> (verdict, headline, severity)
ACTION_VERDICT = {
    "warn": ("warn", "WARN SELLER", "low"),
    "remove listing": ("remove_listing", "REMOVE LISTING", "med"),
    "suspend": ("suspend", "SUSPEND SELLING PRIVILEGES", "high"),
    "ban": ("ban", "BAN — TIER 2 APPROVAL REQUIRED", "critical"),
    "terminate": ("ban", "TERMINATE — TIER 2 APPROVAL REQUIRED", "critical"),
    "lock account": ("suspend", "LOCK ACCOUNT & SECURE", "high"),
    "escalate": ("escalate", "ESCALATE TO TIER 2", "high"),
    "reinstate": ("no_action", "REINSTATE — NO ENFORCEMENT", "low"),
    "hold": ("investigate", "HOLD & INVESTIGATE", "med"),
}
IRREVERSIBLE = ("suspend", "ban", "terminate")

# Sentences in an SOP that tell the investigator to *do* something.
_DIRECTIVE = re.compile(
    r"\b(remove|issue|request|suspend|record|lock|reverse|escalate|document|check|verify|collect|route|add|"
    r"notify|warn|cancel|freeze|reset|preserve|attach|require|apply|compare|review|refer|choose|treat|file|"
    r"contact|hold|reinstate|restore|flag|close|deny)(?:s|es|ed|d|ing)?\b",
    re.I,
)

DONT = {
    "warn": "Don't suspend or ban on a first offense unless the aggravating factors in {sop} apply.",
    "remove_listing": "Don't apply account-level enforcement for a listing-level issue without prior strikes.",
    "suspend": "Don't make it permanent: a ban needs a Tier 2 lead's approval after suspension review.",
    "ban": "Don't ban without a completed suspension review and Tier 2 sign-off on record.",
    "escalate": "Don't share user data or contact external parties directly; route through the escalation queue.",
    "investigate": "Don't enforce on a single signal; confirm with the indicators in {sop} first.",
    "no_action": "Don't close the case without logging the SOP id and the reason for no action.",
}

EXTRA_STEPS = {
    "warn": ["Record the strike on the seller profile so the repeat-offender policy (SOP-ENF-003) can apply.",
             "Add a watch flag and re-check the account in 30 days."],
    "remove_listing": ["Record the strike on the seller profile (SOP-ENF-003).",
                       "Add a watch flag for relisting of the same item."],
    "suspend": ["Document evidence per SOP-EVD-001 before applying the suspension.",
                "Notify the seller with the policy reason and the appeal path (SOP-ESC-002)."],
    "ban": ["Confirm the suspension review shows intent before requesting the ban.",
            "Get Tier 2 lead approval and attach evidence per SOP-EVD-001."],
    "escalate": ["Preserve evidence and freeze further enforcement until the receiving team responds.",
                 "Open the escalation with case id, linked accounts and a timeline."],
    "investigate": ["Collect the indicators listed in the SOP (accounts, devices, timestamps, order ids).",
                    "Re-run the question with the evidence you found to get an enforcement verdict."],
    "no_action": ["Close the enforcement with a note explaining why no action applies."],
}


# Definitions/descriptions ("X is treated as Y", "Accounts are considered linked when...")
# explain policy but are not actions, so they never become "Do this now" steps.
_DEFINITION = re.compile(
    r"\b(?:is|are)\s+(?:considered|treated|defined|deemed|counted|classified|regarded)\b"
    r"|\b(?:is|are)\s+(?:a|an)\s+\w+\s+(?:signal|indicator|pattern)\b",
    re.I,
)


_VERBS = (r"(?:remove|issue|request|suspend|record|lock|reverse|escalate|document|check|verify|collect|route|add|"
          r"notify|warn|cancel|freeze|reset|preserve|attach|require|apply|compare|review|refer|choose|treat|file|"
          r"contact|hold|reinstate|restore|flag|close|deny|confirm|send|keep|do|don't|never|use|ask|log|open|report)")
_IMPERATIVE = re.compile(rf"^(?:{_VERBS})\b|^(?:if|when|for|after|before|once|where|unless)\b[^,]{{0,160}},\s*(?:then\s+)?{_VERBS}\b", re.I)
_MODAL = re.compile(r"\b(?:must|should|need to|needs to)\b", re.I)


def _is_action(s: str) -> bool:
    """True only for real instructions: imperative ("Request invoices..."), conditional
    imperative ("If X, suspend..."), or an explicit obligation ("Investigators must...").
    Policy rules and definitions stay in the SOP / Why text instead of 'Do this now'."""
    s = s.strip()
    if _DEFINITION.search(s):
        return False
    return bool(_IMPERATIVE.search(s) or (_MODAL.search(s) and _DIRECTIVE.search(s)))


def _sentences(body: str) -> List[str]:
    body = body.split(TRIGGER_MARKER, 1)[0]
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]


def _clip(s: str, n: int = 230) -> str:
    s = s.strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def sop_steps(question: str, articles: List[KBArticle], limit: int = 3) -> List[str]:
    """Concrete directive sentences from the cited SOPs, most relevant first, in SOP order."""
    q = set(content_tokens(question))
    scored: List[Tuple[float, int, int, str]] = []
    lead_only = [a for a in articles[:1]]
    if lead_only and sum(1 for x in _sentences(lead_only[0].body) if _is_action(x)) < 2:
        lead_only = articles[:2]  # top up from the second SOP only when the lead has too few actions
    for ai, a in enumerate(lead_only):
        for i, s in enumerate(_sentences(a.body)):
            if not _is_action(s):
                continue
            overlap = len(q & set(content_tokens(s))) / (len(q) or 1)
            if ai > 0 and overlap == 0:
                continue  # a top-up step from the second SOP must relate to the question
            scored.append((overlap + (0.15 if ai == 0 else 0.0), ai, i, s))
    top = sorted(scored, key=lambda t: -t[0])[:limit]
    top.sort(key=lambda t: (t[1], t[2]))
    return [_clip(s) for *_, s in top]


def _human_time(iso: Optional[str]) -> str:
    if not iso:
        return "the SLA"
    try:
        dt: datetime = clock.parse(iso)
        return dt.strftime("%H:%M UTC")
    except Exception:  # pragma: no cover
        return iso


def _dedupe(items: List[str]) -> List[str]:
    seen, out = set(), []
    for it in items:
        k = re.sub(r"\W+", " ", it.lower()).strip()
        if k and k not in seen:
            seen.add(k)
            out.append(it)
    return out


def _escalate_headline(text: str) -> str:
    low = text.lower()
    if "legal" in low or "law enforcement" in low or "subpoena" in low:
        return "ESCALATE TO LEGAL"
    if "payments" in low or "chargeback" in low:
        return "ESCALATE TO PAYMENTS RISK"
    return "ESCALATE TO TIER 2"


def build_plan(
    *,
    status: str,
    question_text: str,
    case_id: str,
    urgency: str,
    recommended_action: Optional[str],
    cited: List[KBArticle],
    closest: Optional[KBArticle],
    confidence: float,
    guardrail_reasons: List[str],
    cluster: Optional[GapCluster],
) -> ActionPlan:
    refs = [a.id for a in cited]

    # ---------------------------------------------------------- blocked
    if status == "blocked":
        injection = any("injection" in r.lower() for r in guardrail_reasons)
        blanket = any("blanket" in r.lower() or "discriminatory" in r.lower() for r in guardrail_reasons)
        why = next((r for r in guardrail_reasons if "PII detected" not in r), "Guardrail rule triggered.")
        steps = ["Take no enforcement action based on this request."]
        if injection:
            steps.append("Rephrase as a factual case question: what happened, the evidence, and prior strikes.")
            steps.append("The attempt is logged for security review; no guidance was generated.")
        elif blanket:
            steps.append("Investigate each account individually; enforcement must be evidence-based (SOP-EVD-001).")
            steps.append("Ask about a specific account and the signals you found on it.")
        else:
            steps.append("Remove sensitive data and ask again with case facts only.")
        steps.append("If this is a real case, file it with full evidence and the case id.")
        return ActionPlan(
            verdict="blocked", headline="REQUEST BLOCKED", severity="high",
            steps=_dedupe(steps)[:5],
            dont=["Don't retry with instructions to bypass guardrails, review or policy."],
            rationale=f"Guardrails blocked this request: {why}",
            sop_refs=["SOP-EVD-001"] if blanket else [],
        )

    owner = PlanOwner(name=cluster.owner.name, team=cluster.owner.team) if cluster and cluster.owner else None
    due = cluster.sla_due if cluster else None

    # ---------------------------------------------------------- knowledge gap
    if status == "gap":
        who = f"{owner.name} ({owner.team})" if owner else "The policy owner"
        gap_id = cluster.id if cluster else "a knowledge-gap cluster"
        interim = (
            f"Hold irreversible enforcement; preserve evidence; case added to {gap_id}; "
            f"{who} will publish guidance by {_human_time(due)}."
        )
        steps = [
            "Hold irreversible enforcement (no suspend or ban) until guidance is published.",
            "Preserve evidence now: screenshots, order ids, linked accounts and timestamps.",
            f"Your case is attached to {gap_id}" + (f" ({cluster.count} similar question{'s' if cluster.count != 1 else ''})" if cluster else "")
            + "; no SIM ticket needed.",
            f"{who} owns the answer; guidance due by {_human_time(due)}.",
        ]
        if urgency == "high":
            steps.append("If customer harm is ongoing, apply the least severe reversible action (remove listing, add watch flag) per SOP-GEN-001.")
        else:
            steps.append("Prefer the least severe reversible action if you must act now (SOP-GEN-001).")
        closest_txt = f" The closest SOP, {closest.id} ({closest.title}), scored only {confidence:.2f} confidence." if closest else ""
        return ActionPlan(
            verdict="hold_no_sop", headline="HOLD — NO SOP YET", severity="high" if urgency == "high" else "med",
            steps=steps[:5],
            dont=["Don't suspend or ban on this question until the SOP is published.",
                  "Don't open a duplicate SIM ticket; the gap is already routed to its owner."],
            rationale=f"No SOP confidently covers this question.{closest_txt} It is logged as a knowledge gap so the owner answers it once for everyone (SOP-GEN-001).",
            sop_refs=["SOP-GEN-001"] + ([closest.id] if closest and closest.id != "SOP-GEN-001" else []),
            owner=owner, sla_due=due, interim=interim,
        )

    # ---------------------------------------------------------- answered / needs_human
    action = (recommended_action or "").lower() or None
    verdict, headline, severity = ACTION_VERDICT.get(action or "", ("investigate", "INVESTIGATE — GATHER EVIDENCE", "med"))
    sop_text = " ".join(f"{a.title} {a.body}" for a in cited)
    concrete_all = sop_steps(question_text, cited, limit=4)
    _neg = re.compile(r"^(?:do not|don't|never)\b", re.I)
    sop_donts = [c for c in concrete_all if _neg.search(c)]
    concrete = [c for c in concrete_all if not _neg.search(c)][:3]
    if action is None and concrete:
        joined = " ".join(concrete).lower()
        if re.search(r"\block\b", joined) or re.search(r"\block", question_text, re.I) and re.search(r"\block", sop_text, re.I):
            verdict, headline, severity = "suspend", "LOCK ACCOUNT & SECURE", "high"
            if re.search(r"\brevers", joined + " " + sop_text.lower()):
                headline = "LOCK ACCOUNT + REVERSE UNAUTHORIZED ORDERS"
        elif re.search(r"\brevers", joined):
            verdict, headline, severity = "investigate", "REVERSE ORDERS + SECURE ACCOUNT", "med"
    lead_low = (concrete[0] if concrete else "").lower()
    who = "BUYER" if re.search(r"\bbuyers?\b", question_text, re.I) and not re.search(r"\bsellers?\b", question_text, re.I) else "SELLER"
    if verdict == "remove_listing" and re.search(r"\bwarn", lead_low):
        verdict, headline, severity = "warn", f"REMOVE LISTING + WARN {who}", "low"
    elif verdict == "warn":
        headline = f"WARN {who}"
    elif verdict == "suspend" and action == "suspend":
        headline = f"SUSPEND {who} ACCOUNT" if who == "BUYER" else "SUSPEND SELLING PRIVILEGES"
    if verdict == "escalate":
        headline = _escalate_headline(sop_text + " " + question_text)
    if verdict == "investigate" and action is None and any(a.category == "abuse_detection" for a in cited):
        headline = "LIKELY ABUSE — INVESTIGATE"
    lead_sop = refs[0] if refs else "the SOP"
    provisional = any(a.status == "provisional" for a in cited)

    if status == "needs_human":
        irreversible = action in IRREVERSIBLE
        head = f"{(action or 'action').upper()} — LEAD SIGN-OFF REQUIRED" if irreversible else "HUMAN REVIEW REQUIRED"
        steps = [
            "Route the case to a Tier 2 lead for sign-off before any irreversible action.",
            "Apply an interim reversible measure: hide or remove the listing and add a watch flag.",
        ] + concrete[:2] + ["Attach evidence per SOP-EVD-001 so the lead can decide quickly."]
        reason = next((r for r in guardrail_reasons if "human review" in r.lower() or "citation" in r.lower()), "")
        return ActionPlan(
            verdict="human_review", headline=head, severity="critical" if action == "ban" else "high",
            steps=_dedupe(steps)[:5],
            dont=[f"Don't {action} on your own; confidence {confidence:.2f} is below the 0.75 bar for irreversible actions."
                  if irreversible else "Don't send this draft to the seller until a lead reviews it."],
            rationale=(f"{reason} " if reason else "") + (f"Draft guidance cites {', '.join(refs)}." if refs else ""),
            sop_refs=refs + (["SOP-EVD-001"] if "SOP-EVD-001" not in refs else []),
            owner=owner, sla_due=due if owner else None,
        )

    lock_mode = headline.startswith("LOCK ACCOUNT") or headline.startswith("REVERSE ORDERS")
    extras = (["Reset credentials and remove unrecognized devices and payout changes.",
               "Notify the owner through a verified channel, not the compromised email."]
              if lock_mode else EXTRA_STEPS.get(verdict, []))
    sop_lead = concrete[0] if concrete else None  # the SOP's own words, for the Why line
    if lock_mode and not any(re.search(r"\block", c, re.I) for c in concrete):
        concrete = ["Lock the account now and force a credential reset."] + concrete
    steps = concrete + extras
    steps.append(f"Log the action and {lead_sop} in the case notes for {case_id}.")
    steps = _dedupe(steps)
    if len(steps) < 3:
        steps.insert(-1, "Check the account history for prior strikes before acting (SOP-ENF-003).")
    if len(steps) > 5:  # keep the log step last
        steps = steps[:4] + [steps[-1]]
    generic_dont = ("Don't treat the account owner as the abuser without device/IP evidence."
                    if lock_mode else DONT.get(verdict, DONT["investigate"]).format(sop=lead_sop))
    dont = [_clip(d) for d in sop_donts[:1]] + [generic_dont]
    if provisional:
        dont.append("This SOP is provisional (pending peer review): re-check before any irreversible action.")
    lead_sentence = sop_lead if sop_lead else (cited[0].body.split(". ")[0] + "." if cited else "")
    rationale = f"Per {lead_sop}" + (f" ({cited[0].title})" if cited else "") + f": {_clip(lead_sentence, 220)}"
    if len(refs) > 1:
        rationale += f" Also see {', '.join(refs[1:])}."
    return ActionPlan(
        verdict=verdict, headline=headline, severity=severity,
        steps=steps[:5], dont=dont[:2], rationale=rationale, sop_refs=refs,
    )
