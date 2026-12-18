"""Orchestrator - runs the multi-agent pipeline for each question.

For every question it:
  1. creates a Blackboard (shared memory the agents read/write - see agents/base.py)
  2. runs the 8 agents in order, timing each one and appending an AgentStep to
     the question's trace
  3. publishes live events to the SSE bus so the UI can animate the trace
  4. decides the final status (answered / needs_human / gap / blocked)

It also implements the continuous-learning loop: `resolve_gap()` ingests an
SME answer as a new KB article and re-answers the cluster's pending questions.
"""
from __future__ import annotations

import asyncio
import os
import random
import time
from typing import List, Optional, Tuple

from .agents import PIPELINE, Blackboard
from .agents.curator import build_article
from .bus import EventBus, bus as default_bus
from .evals import summarize
from .guardrails import redact_pii
from .models import GapCluster, GuardrailResult, KBArticle, Question, now_iso
from .store import Store, store as default_store


def agent_delay() -> float:
    """Artificial per-agent delay (seconds) so the UI can animate the trace."""
    env = os.getenv("AGENT_DELAY_MS")
    if env is not None and env.strip() != "":
        return max(0.0, float(env)) / 1000.0
    return random.uniform(0.15, 0.40)


def random_case_id() -> str:
    return f"CASE-{random.randint(10000, 99999)}"


class Orchestrator:
    def __init__(self, store: Store = default_store, bus: EventBus = default_bus) -> None:
        self.store = store
        self.bus = bus
        self.agents = [cls() for cls in PIPELINE]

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
    async def _run_pipeline(self, q: Question, raw_text: str) -> Question:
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

        self.bus.publish("question_done", q)
        if bb.cluster is not None and bb.cluster_changed:
            self.bus.publish("gap_updated", bb.cluster)
        self.bus.publish("evals", summarize(self.store.questions.values()))
        return q

    # ------------------------------------------------- continuous learning
    async def resolve_gap(
        self, cluster_id: str, answer: str, title: Optional[str] = None
    ) -> Tuple[GapCluster, KBArticle, List[Question]]:
        cluster = self.store.gaps.get(cluster_id)
        if cluster is None:
            raise KeyError(cluster_id)

        # 1) Curator turns the SME answer into a KB article and we re-index.
        article = build_article(self.store, cluster, answer, title)
        self.store.add_article(article)
        cluster.status = "resolved"
        cluster.resolution = answer.strip()
        self.bus.publish("kb_updated", article)
        self.bus.publish("gap_updated", cluster)

        # 2) Re-answer the questions that were waiting on this gap.
        pending = [
            self.store.questions[qid]
            for qid in cluster.question_ids
            if qid in self.store.questions and self.store.questions[qid].status in ("gap", "needs_human")
        ]
        reanswered: List[Question] = []
        for q in pending:
            q.answer, q.confidence, q.citations, q.eval = None, None, [], None
            q.guardrail = GuardrailResult()
            reanswered.append(await self._run_pipeline(q, raw_text=q.text))
        return cluster, article, reanswered


orchestrator = Orchestrator()
