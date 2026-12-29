"""Orchestrator - runs the multi-agent pipeline for each question.

For every question it:
  1. creates a Blackboard (shared memory the agents read/write - see agents/base.py)
  2. runs the 9 agents in order (the last, ActionPlanner, writes the Action Verdict + QC), timing each one and appending an AgentStep to
     the question's trace
  3. publishes live events to the SSE bus so the UI can animate the trace
  4. decides the final status (answered / needs_human / gap / blocked)

It also implements the continuous-learning loop: `resolve_gap()` ingests an
SME answer as a *provisional* KB article, re-answers the cluster's pending
questions and runs the VerifierAgent; `review_gap()` is the two-person rule
(a second person approves -> verified, or rejects -> article withdrawn, gap
reopened); `feedback()` records investigator thumbs up/down, which feeds
post-resolution monitoring.
"""
from __future__ import annotations

import asyncio
import os
import random
import time
from typing import List, Optional, Tuple

from . import clock, verification as V
from .agents import PIPELINE, Blackboard, VerifierAgent
from .agents.curator import build_article
from .agents.drafter import PROVISIONAL_PREFIX
from .agents.gap_detector import is_gap_condition
from .bus import EventBus, bus as default_bus
from .evals import summarize
from .guardrails import redact_pii
from .models import AgentStep, GapCluster, GuardrailResult, KBArticle, Question, now_iso
from .store import Store, store as default_store


def agent_delay() -> float:
    """Artificial per-agent delay (seconds) so the UI can animate the trace."""
    env = os.getenv("AGENT_DELAY_MS")
    if env is not None and env.strip() != "":
        return max(0.0, float(env)) / 1000.0
    return random.uniform(0.15, 0.40)


def random_case_id() -> str:
    return f"CASE-{random.randint(10000, 99999)}"


class ConflictError(Exception):
    """Request not allowed in the cluster's current state (HTTP 409)."""


class ReviewError(Exception):
    """Two-person rule violated (HTTP 400)."""


class Orchestrator:
    def __init__(self, store: Store = default_store, bus: EventBus = default_bus) -> None:
        self.store = store
        self.bus = bus
        self.agents = [cls() for cls in PIPELINE]
        self.verifier = VerifierAgent()
        self._bg: set = set()

    # ------------------------------------------------------------------ ask
    async def ask(self, text: str, investigator: Optional[str] = None, case_id: Optional[str] = None) -> Question:
        q = Question(
            id=self.store.next_question_id(),
            text=text,  # replaced by the redacted text in IntakeAgent before any publish
            investigator=(investigator or "Demo Investigator").strip() or "Demo Investigator",
            case_id=(case_id or random_case_id()).strip() or random_case_id(),
            created_at=now_iso(),
        )
        # Redact before the very first event so raw PII never reaches the UI.
        q.text = redact_pii(" ".join(text.split()))[0]
        self.store.add_question(q)
        self.bus.publish("question_received", q)
        return await self._run_pipeline(q, raw_text=text)

    # ------------------------------------------------------------- pipeline
    async def _run_pipeline(self, q: Question, raw_text: str, fresh: bool = True) -> Question:
        gen = self.store.generation
        q.status, q.trace = "processing", []
        bb = Blackboard(question=q, raw_text=raw_text, store=self.store)

        for agent in self.agents:
            t0 = time.perf_counter()
            delay = agent_delay()
            if delay:
                await asyncio.sleep(delay)
            if self.store.generation != gen:  # /api/reset happened mid-flight
                return q
            step = await agent.run(bb)
            step.ms = int((time.perf_counter() - t0) * 1000)
            q.trace.append(step)
            self.bus.publish("agent_step", {"question_id": q.id, "step": step.model_dump(mode="json")})

        # ---- final status from what the agents wrote on the blackboard ----
        q.answer = bb.answer
        q.confidence = round(bb.confidence, 3) if bb.verdict != "block" else 0.0
        if bb.verdict == "block":
            q.status = "blocked"
        elif bb.verdict == "needs_human":
            q.status = "needs_human"
        elif bb.is_gap:
            q.status = "gap"
        else:
            q.status = "answered"

        if fresh and self.store.qc.maybe_sample(q):  # ~20% human QC audit sample
            self.bus.publish("qc_updated", self.store.qc.summary(self.store, full=False))
        self.bus.publish("question_done", q)
        if bb.cluster is not None and bb.cluster_changed:
            self.bus.publish("gap_updated", bb.cluster)
        if fresh:  # post-resolution monitoring: later questions answered from a learned SOP
            monitored = V.record_answer(self.store, q)
            if monitored is not None:
                self.bus.publish("gap_updated", monitored)
        self.bus.publish("evals", summarize(self.store.questions.values()))
        return q

    # ------------------------------------------------------- dry-run probe
    async def probe(self, text: str, store=None) -> dict:
        """Run a question through Intake..Evaluator with NO side effects
        (not stored, no events, no gap clustering). Used by the Verifier.
        `store` may be a stand-in exposing `.index` and `.kb` (held-out index)."""
        q = Question(id=self.store.next_probe_id(), text=text, investigator="VerifierAgent",
                     case_id="PROBE", created_at=now_iso())
        bb = Blackboard(question=q, raw_text=text, store=store or self.store)
        for agent in self.agents:
            if agent.name in ("GapDetectorAgent", "CuratorAgent", "ActionPlannerAgent"):
                continue
            await agent.run(bb)
        answered = not is_gap_condition(bb) and bb.verdict != "block"
        return {"answered": answered, "cited": list(bb.cited_ids), "confidence": round(bb.confidence, 3)}

    # ------------------------------------------------------------ feedback
    def feedback(self, qid: str, helpful: bool, note: Optional[str] = None) -> Question:
        q = self.store.get_question(qid)
        if q is None:
            raise KeyError(qid)
        if helpful:
            q.feedback.helpful_votes += 1
        else:
            q.feedback.unhelpful_votes += 1
        if note and note.strip():
            q.feedback.notes = (q.feedback.notes + [redact_pii(note.strip())[0][:300]])[-5:]
        for cluster in V.record_feedback(self.store, q, helpful):
            self.bus.publish("gap_updated", cluster)
        self.bus.publish("question_done", q)
        self.bus.publish("evals", summarize(self.store.questions.values()))
        return q

    # ------------------------------------------------- continuous learning
    async def resolve_gap(
        self, cluster_id: str, answer: str, title: Optional[str] = None, resolved_by: Optional[str] = None,
    ) -> Tuple[GapCluster, KBArticle, List[Question], List[AgentStep]]:
        cluster = self.store.gaps.get(cluster_id)
        if cluster is None:
            raise KeyError(cluster_id)
        if cluster.status in ("pending_review", "resolved"):
            raise ConflictError(f"{cluster_id} is {cluster.status}; it can only be resolved while open, escalated or reopened")
        resolved_by = (resolved_by or (cluster.owner.name if cluster.owner else "SME")).strip() or "SME"
        trace: List[AgentStep] = []

        # 0) Verifier checks that must run on the raw SME text, before ingest.
        scan, quarantine, conflict, conflicts = self.verifier.pre_ingest(self.store, answer)
        clean_answer = redact_pii(answer)[0]

        # 1) Curator turns the SME answer into a PROVISIONAL KB article and we re-index.
        if cluster.article_id:  # re-resolving a reopened gap supersedes the old article
            old = self.store.article(cluster.article_id)
            if old is not None and old.status != "rejected":
                old.status = "rejected"
                self.bus.publish("kb_updated", old)
        article = build_article(self.store, cluster, clean_answer, title)
        article.status = "provisional"
        article.quarantined = quarantine
        article.owner = f"{resolved_by} ({cluster.owner.team})" if cluster.owner else resolved_by
        self.store.add_article(article)
        now = clock.utcnow()
        cluster.status = "pending_review"
        cluster.resolution = clean_answer.strip()
        cluster.article_id = article.id
        cluster.resolved_by = resolved_by
        cluster.resolved_at = clock.iso(now)
        if cluster.assigned_at:
            cluster.time_to_resolve_hours = round(clock.sla_hours_between(cluster.assigned_at, now), 1)
        trace.append(AgentStep(
            agent="CuratorAgent", status="warn" if quarantine else "ok",
            summary=f"Ingested {article.id} as PROVISIONAL" + (" (quarantined: held out of retrieval)" if quarantine else "")
                    + f"; KB re-indexed ({len(self.store.retrievable())} retrievable articles)",
            detail={"article_id": article.id, "resolved_by": resolved_by},
        ))
        self.bus.publish("kb_updated", article)
        self.bus.publish("gap_updated", cluster)

        # 2) Re-answer the questions that were waiting on this gap (Verifier check 3).
        pending = [
            self.store.questions[qid]
            for qid in cluster.question_ids
            if qid in self.store.questions and self.store.questions[qid].status in ("gap", "needs_human")
        ]
        before = {q.id: q.confidence for q in pending}
        reanswered: List[Question] = []
        for q in pending:
            q.answer, q.confidence, q.citations, q.eval = None, None, [], None
            q.guardrail = GuardrailResult()
            q = await self._run_pipeline(q, raw_text=q.text, fresh=False)
            q.trace.append(self.verifier.reanswer_step(q, article.id, before.get(q.id)))
            self.bus.publish("question_done", q)
            reanswered.append(q)

        # 3) Remaining verification checks.
        trace += await self.verifier.verify(self, cluster, article, scan, conflict, conflicts, before, reanswered)
        self.bus.publish("gap_updated", cluster)
        self.bus.publish("evals", summarize(self.store.questions.values()))
        return cluster, article, reanswered, trace

    # ------------------------------------------------ two-person peer review
    async def review_gap(self, cluster_id: str, reviewer: str, approve: bool, note: Optional[str] = None) -> Tuple[GapCluster, KBArticle]:
        cluster = self.store.gaps.get(cluster_id)
        if cluster is None:
            raise KeyError(cluster_id)
        if cluster.status != "pending_review" or not cluster.article_id or cluster.verification is None:
            raise ConflictError(f"{cluster_id} is {cluster.status}; only pending_review gaps can be reviewed")
        reviewer = reviewer.strip()
        if reviewer.lower() == (cluster.resolved_by or "").strip().lower():
            raise ReviewError(f"Two-person rule: the reviewer must be different from the resolver ({cluster.resolved_by})")
        article = self.store.article(cluster.article_id)
        if article is None:
            raise KeyError(cluster.article_id)
        v = cluster.verification
        scan = V.get_check(v, V.CHECK_GUARDRAIL)
        if approve and scan is not None and scan.state == "fail":
            raise ConflictError("Cannot approve: the SME answer failed the guardrail scan. Reject it and ask the owner to rewrite it.")

        v.reviewer, v.review_note = reviewer, (note or None)
        V.set_check(v, V.peer_decision(reviewer, approve, note))
        if approve:
            article.status = "verified"
            article.quarantined = False
            cluster.status = "resolved"
            v.verified_by, v.verified_at = reviewer, now_iso()
            self.store.reindex()
            # Answers that cited the provisional article are no longer provisional.
            for q in self.store.questions.values():
                if q.answer and PROVISIONAL_PREFIX in q.answer and any(c.id == article.id for c in q.citations):
                    q.answer = q.answer.replace(PROVISIONAL_PREFIX + " ", "").replace(PROVISIONAL_PREFIX, "")
                    self.bus.publish("question_done", q)
        else:
            article.status = "rejected"
            self.store.reindex()  # withdrawn from retrieval
            V.reopen(cluster)     # same owner, fresh SLA
            # Withdraw answers that relied on the rejected article: re-run them (they become gaps again).
            stale = [q for q in self.store.questions.values() if any(c.id == article.id for c in q.citations)]
            if stale:
                task = asyncio.create_task(self._rerun(stale))
                self._bg.add(task)
                task.add_done_callback(self._bg.discard)
        V.recompute(cluster)
        self.bus.publish("kb_updated", article)
        self.bus.publish("gap_updated", cluster)
        self.bus.publish("evals", summarize(self.store.questions.values()))
        return cluster, article

    # ------------------------------------------------------ human QC audit
    def qc_review(self, qid: str, verdict: str, reviewer: str, note: Optional[str] = None) -> dict:
        res = self.store.qc.review(self.store, qid, verdict, reviewer, note)
        for cluster in res["changed_clusters"]:
            self.bus.publish("gap_updated", cluster)
        if verdict == "incorrect":
            q = self.store.get_question(qid)
            for c in (q.citations if q else []):
                a = self.store.article(c.id)
                if a is not None:
                    self.bus.publish("kb_updated", a)
        self.bus.publish("qc_updated", self.store.qc.summary(self.store, full=False))
        return res["record"]

    async def _rerun(self, questions: List[Question]) -> None:
        for q in questions:
            q.answer, q.confidence, q.citations, q.eval = None, None, [], None
            q.guardrail = GuardrailResult()
            await self._run_pipeline(q, raw_text=q.text, fresh=False)


orchestrator = Orchestrator()
