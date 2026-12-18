"""VerifierAgent - the 9th agent. Runs when a gap owner (SME) fills a gap and
answers the question "how do we know this answer is correct?".

It is not part of the per-question pipeline; the Orchestrator calls it from
resolve_gap(). Each check becomes an AgentStep in the resolve trace (returned
by POST /api/gaps/{id}/resolve) and is stored on cluster.verification. The
check logic itself lives in app/verification.py.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Optional

from .. import verification as V
from ..models import AgentStep, GapCluster, KBArticle, Question, Verification

if TYPE_CHECKING:  # pragma: no cover
    from ..orchestrator import Orchestrator


class VerifierAgent:
    name = "VerifierAgent"

    def _step(self, check, **detail) -> AgentStep:
        status = {"pass": "ok", "pending": "warn", "fail": "blocked"}[check.state]
        mark = {"pass": "PASS", "pending": "PENDING", "fail": "FAIL"}[check.state]
        return AgentStep(agent=self.name, status=status, summary=f"{check.name}: {mark} - {check.detail}", detail=detail or None)

    # -- before ingest -------------------------------------------------------
    def pre_ingest(self, store, answer: str, exclude_id: Optional[str] = None):
        scan, quarantine = V.guardrail_scan(answer)
        conflict, conflicts = V.conflict_check(store, answer, exclude_id)
        return scan, quarantine, conflict, conflicts

    # -- after ingest + re-answer ---------------------------------------------
    async def verify(
        self,
        orch: "Orchestrator",
        cluster: GapCluster,
        article: KBArticle,
        scan, conflict, conflicts: List[str],
        before: Dict[str, Optional[float]],
        reanswered: List[Question],
    ) -> List[AgentStep]:
        v = Verification(article_id=article.id, resolved_by=cluster.resolved_by, conflicts=conflicts)
        steps: List[AgentStep] = []

        V.set_check(v, scan)
        steps.append(self._step(scan))
        V.set_check(v, conflict)
        steps.append(self._step(conflict, conflicts=conflicts))

        cov_check, cov = V.coverage_check(before, reanswered, article.id)
        v.coverage = cov
        V.set_check(v, cov_check)
        steps.append(self._step(cov_check, **cov))

        paraphrases = await V.make_paraphrases(cluster.sample_questions, 3)
        held_out = V.held_out_store(orch.store, article)
        results = []
        for text in paraphrases:
            r = await orch.probe(text, store=held_out)
            results.append({
                "text": text,
                "answered": r["answered"],
                "cites_article": article.id in r["cited"],
                "confidence": r["confidence"],
            })
        v.probes = results
        probe = V.probe_check(results, article.id)
        V.set_check(v, probe)
        steps.append(self._step(probe, probes=results))

        backup = cluster.owner.backup if cluster.owner else None
        peer = V.peer_pending(cluster.resolved_by or "owner", backup)
        V.set_check(v, peer)
        steps.append(self._step(peer))

        mon = V.monitoring_check(v)
        V.set_check(v, mon)
        steps.append(self._step(mon))

        cluster.verification = v
        V.recompute(cluster)
        return steps

    def reanswer_step(self, q: Question, article_id: str, before: Optional[float]) -> AgentStep:
        cites = any(c.id == article_id for c in q.citations)
        ok = q.status == "answered" and cites
        return AgentStep(
            agent=self.name,
            status="ok" if ok else "warn",
            summary=(
                f"Re-answer test: {'now cites' if cites else 'does NOT cite'} {article_id}; "
                f"confidence {(before or 0):.2f} -> {(q.confidence or 0):.2f} ({q.status})"
            ),
            detail={"article_id": article_id, "before": before, "after": q.confidence},
        )
