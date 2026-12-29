"""CuratorAgent - owns the knowledge base lifecycle.

1. In the pipeline: when a gap cluster has just been escalated, draft a
   proposed SOP article for the SME / policy owner to review.
2. On SME resolution (POST /api/gaps/{id}/resolve): turn the SME answer into a
   new KB article (source "sme_learned"), re-index the retriever, and mark the
   cluster resolved. The orchestrator then re-answers the cluster's pending
   questions - closing the continuous-learning loop.
"""
from __future__ import annotations

from typing import Optional

from .. import llm
from ..models import GapCluster, KBArticle, ProposedSOP, now_iso
from .base import BaseAgent, Blackboard


def _titleize(label: str) -> str:
    return label[:1].upper() + label[1:] if label else "Untitled gap"


def template_proposal(cluster: GapCluster, closest: list) -> ProposedSOP:
    samples = "\n".join(f"  - {s}" for s in cluster.sample_questions[:5])
    refs = ", ".join(closest) if closest else "none"
    title = f"Proposed SOP: {_titleize(cluster.label)}"
    body = (
        f"Why: {cluster.count} investigators asked about this with no SOP coverage "
        f"(~{cluster.est_hours_saved:.0f}h of SIM wait time).\n"
        f"Questions raised:\n{samples}\n\n"
        "Draft structure for the policy owner to complete:\n"
        "1. Scope - which listings/accounts this covers.\n"
        "2. Indicators - signals investigators should look for.\n"
        "3. Decision matrix - when to warn vs suspend vs escalate (reversible first).\n"
        "4. Evidence required - align with SOP-EVD-001.\n"
        "5. Escalation path - owning team and SLA.\n"
        f"Related existing SOPs: {refs}."
    )
    return ProposedSOP(title=title, body=body)


async def draft_proposal(cluster: GapCluster, closest: list) -> ProposedSOP:
    proposal = template_proposal(cluster, closest)
    if llm.llm_enabled():
        text = await llm.complete(
            system="You draft concise Trust & Safety SOP proposals for a policy owner to approve. Mark assumptions clearly.",
            prompt=f"Recurring unanswered investigator questions:\n{chr(10).join(cluster.sample_questions)}\n\n"
                   f"Draft an SOP (scope, indicators, decision matrix, evidence, escalation) in under 200 words.",
            max_tokens=500,
        )
        if text:
            proposal.body = text + "\n\n(LLM draft - requires SME approval)"
    return proposal


def build_article(store, cluster: GapCluster, answer: str, title: Optional[str]) -> KBArticle:
    """SME answer -> KB article. We append the questions that triggered it as
    'trigger phrases' so future paraphrases retrieve the new article."""
    final_title = (title or (cluster.proposed_sop.title.replace("Proposed SOP: ", "") if cluster.proposed_sop else _titleize(cluster.label))).strip()
    triggers = " ".join(cluster.sample_questions)
    body = f"{answer.strip()}\n\nApplies to questions like: {triggers}"
    return KBArticle(
        id=store.next_learned_id(),
        title=final_title,
        category=cluster.category,
        body=body,
        source="sme_learned",
        created_at=now_iso(),
    )


class CuratorAgent(BaseAgent):
    name = "CuratorAgent"
    next_agent = "ActionPlannerAgent"

    async def run(self, bb: Blackboard):
        c = bb.cluster
        if c is None or not bb.escalated_now:
            memo = self.handoff(bb, "No KB change needed.")
            if c is not None:
                return self.step(f"Watching {c.id} ({c.count} question(s), escalates at 3)", message=memo)
            return self.step("No KB change needed", message=memo)
        closest = [a.id for a, _ in bb.retrieved[:2]]
        c.proposed_sop = await draft_proposal(c, closest)
        who = f"{c.owner.name} ({c.owner.team})" if c.owner else "the SME queue"
        memo = self.handoff(bb, f"Drafted '{c.proposed_sop.title}' and routed {c.id} to {who}.")
        return self.step(
            f"Escalated {c.id} to {c.owner.name if c.owner else 'SME'} with proposed SOP draft",
            status="warn",
            cluster_id=c.id,
            proposed_title=c.proposed_sop.title,
            message=memo,
        )
