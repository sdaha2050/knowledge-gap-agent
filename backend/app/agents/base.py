"""BaseAgent + the shared Blackboard that agents use to talk to each other.

HOW AGENTS "TALK" (read this first if you are demoing the code)
-----------------------------------------------------------------
Agents never call each other directly. The Orchestrator creates ONE
`Blackboard` per question and hands it to each agent in turn:

    Intake -> Classifier -> Retriever -> Drafter -> Guardrail
           -> Evaluator -> GapDetector -> Curator

Each agent READS what earlier agents wrote (e.g. the Drafter reads
`bb.retrieved` written by the Retriever) and WRITES its own results
(e.g. `bb.answer`, `bb.confidence`). On top of the structured fields,
agents leave short human-readable memos for the next agent with
`bb.post(sender, recipient, note)` - those memos are shown in the UI
trace so the audience can literally see the agents handing work off.

This "blackboard" pattern keeps every agent small, independently
testable, and easy to swap (e.g. replace the TF-IDF Retriever with a
vector DB without touching any other agent).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from ..models import AgentStep, GapCluster, KBArticle, Question

if TYPE_CHECKING:  # pragma: no cover
    from ..store import Store


@dataclass
class Blackboard:
    """Shared working memory for one question as it flows through the pipeline."""

    question: Question          # the public record (what the UI sees)
    raw_text: str               # original text - never persisted (may hold PII)
    store: "Store"              # KB + gap clusters (long-term memory)

    # Written by IntakeAgent
    clean_text: str = ""
    pii_kinds: List[str] = field(default_factory=list)
    entities: Dict[str, Any] = field(default_factory=dict)

    # Written by ClassifierAgent
    category: str = "sop_lookup"
    urgency: str = "low"

    # Written by RetrieverAgent
    retrieved: List[Tuple[KBArticle, float]] = field(default_factory=list)

    # Written by DrafterAgent
    answer: Optional[str] = None
    confidence: float = 0.0
    coverage: float = 0.0
    abstained: bool = False
    recommended_action: Optional[str] = None
    cited_ids: List[str] = field(default_factory=list)

    # Written by GuardrailAgent
    verdict: str = "pass"
    reasons: List[str] = field(default_factory=list)

    # Written by GapDetectorAgent
    is_gap: bool = False
    cluster: Optional[GapCluster] = None
    cluster_changed: bool = False
    escalated_now: bool = False

    # Agent-to-agent memos (the "conversation" between agents)
    messages: List[Dict[str, str]] = field(default_factory=list)

    def post(self, sender: str, recipient: str, note: str) -> None:
        self.messages.append({"from": sender, "to": recipient, "note": note})


class BaseAgent:
    """Every agent has a name and a single `run(bb) -> AgentStep` method."""

    name: str = "BaseAgent"
    next_agent: str = ""  # who we hand off to (only used for memos)

    async def run(self, bb: Blackboard) -> AgentStep:  # pragma: no cover - abstract
        raise NotImplementedError

    # Helper so subclasses stay tiny.
    def step(self, summary: str, status: str = "ok", **detail: Any) -> AgentStep:
        return AgentStep(agent=self.name, status=status, summary=summary, detail=detail or None)

    def handoff(self, bb: Blackboard, note: str) -> Dict[str, str]:
        bb.post(self.name, self.next_agent or "Orchestrator", note)
        return bb.messages[-1]


def timed() -> float:
    return time.perf_counter()
