"""Pydantic models that mirror the shared JSON contract (CONTRACT.md).

Do not rename fields here without updating the contract: the React frontend
is built against these exact shapes.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

Category = Literal[
    "enforcement_action",
    "abuse_detection",
    "sop_lookup",
    "evidence_threshold",
    "escalation_path",
    "policy_ambiguity",
]
CATEGORIES: List[str] = [
    "enforcement_action",
    "abuse_detection",
    "sop_lookup",
    "evidence_threshold",
    "escalation_path",
    "policy_ambiguity",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AgentStep(BaseModel):
    agent: str
    status: Literal["ok", "warn", "blocked"] = "ok"
    summary: str
    ms: int = 0
    detail: Optional[Dict[str, Any]] = None


class Citation(BaseModel):
    id: str
    title: str
    score: float


class GuardrailResult(BaseModel):
    verdict: Literal["pass", "block", "needs_human"] = "pass"
    reasons: List[str] = Field(default_factory=list)


class AnswerEval(BaseModel):
    groundedness: float
    relevance: float
    citation_present: bool
    guardrail_pass: bool
    overall: float


class Question(BaseModel):
    id: str
    text: str
    investigator: str
    case_id: str
    created_at: str
    category: str = "sop_lookup"
    urgency: Literal["low", "med", "high"] = "low"
    status: Literal["answered", "needs_human", "gap", "blocked", "processing"] = "processing"
    answer: Optional[str] = None
    confidence: Optional[float] = None
    citations: List[Citation] = Field(default_factory=list)
    guardrail: GuardrailResult = Field(default_factory=GuardrailResult)
    eval: Optional[AnswerEval] = None
    gap_cluster_id: Optional[str] = None
    trace: List[AgentStep] = Field(default_factory=list)


class ProposedSOP(BaseModel):
    title: str
    body: str


class GapCluster(BaseModel):
    id: str
    label: str
    category: str
    question_ids: List[str] = Field(default_factory=list)
    count: int = 0
    status: Literal["open", "escalated", "resolved"] = "open"
    first_seen: str
    last_seen: str
    sample_questions: List[str] = Field(default_factory=list)
    proposed_sop: Optional[ProposedSOP] = None
    resolution: Optional[str] = None
    est_hours_saved: float = 0.0


class KBArticle(BaseModel):
    id: str
    title: str
    category: str
    body: str
    source: Literal["seed", "sme_learned"] = "seed"
    created_at: str


class EvalSummary(BaseModel):
    total: int = 0
    answered_rate: float = 0.0
    avg_confidence: float = 0.0
    avg_groundedness: float = 0.0
    guardrail_block_rate: float = 0.0
    needs_human_rate: float = 0.0
    gap_rate: float = 0.0
    hours_saved: float = 0.0
    by_category: Dict[str, int] = Field(default_factory=dict)


# ---- request bodies ----
class AskRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    investigator: Optional[str] = None
    case_id: Optional[str] = None


class ResolveRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=20000)
    title: Optional[str] = None


class SimStartRequest(BaseModel):
    interval_sec: Optional[float] = None


class ResolveResponse(BaseModel):
    cluster: GapCluster
    article: KBArticle
    reanswered: List[Question]
