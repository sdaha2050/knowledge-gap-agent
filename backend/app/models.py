"""Pydantic models that mirror the shared JSON contract (CONTRACT.md).

Do not rename fields here without updating the contract: the React frontend
is built against these exact shapes.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, computed_field

from . import clock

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
    return clock.now_iso()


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


Verdict = Literal["warn", "suspend", "ban", "remove_listing", "escalate", "investigate",
                  "hold_no_sop", "human_review", "blocked", "no_action"]


class PlanOwner(BaseModel):
    name: str
    team: str


class ActionPlan(BaseModel):
    """The Action Verdict: what the investigator should do next (see action_planner.py)."""
    verdict: Verdict
    headline: str                       # mono-caps verb phrase, e.g. "WARN SELLER"
    severity: Literal["low", "med", "high", "critical"] = "med"
    steps: List[str] = Field(default_factory=list)     # 3-5 imperative steps
    dont: List[str] = Field(default_factory=list)      # 1-2 guard lines
    rationale: str = ""                 # 1-2 sentences, cites SOP ids
    sop_refs: List[str] = Field(default_factory=list)
    owner: Optional[PlanOwner] = None   # knowledge gaps: who will publish guidance
    sla_due: Optional[str] = None
    interim: Optional[str] = None


class QCCheck(BaseModel):
    name: str
    passed: bool
    detail: str = ""


class QCResult(BaseModel):
    """Automated per-answer quality control (see qc.py)."""
    status: Literal["pass", "flagged"] = "pass"
    checks: List[QCCheck] = Field(default_factory=list)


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
    action_plan: Optional[ActionPlan] = None
    qc: Optional[QCResult] = None
    feedback: "QuestionFeedback" = Field(default_factory=lambda: QuestionFeedback())


class QuestionFeedback(BaseModel):
    helpful_votes: int = 0
    unhelpful_votes: int = 0
    notes: List[str] = Field(default_factory=list)  # last few investigator notes (PII-redacted)


class ProposedSOP(BaseModel):
    title: str
    body: str


class Owner(BaseModel):
    """Who must answer a gap (see data/owners.json + owners.py)."""
    name: str
    team: str
    backup: str
    sla_hours: float = 48.0
    routed_by: str = ""  # e.g. "keyword 'vat'" or "category default (enforcement_action)"


class VerificationCheck(BaseModel):
    name: str
    passed: bool
    state: Literal["pass", "fail", "pending"] = "pass"
    detail: str = ""


class Verification(BaseModel):
    """How we know a filled gap is correct - see verification.py."""
    status: Literal["verified", "pending_review", "at_risk", "failed", "reopened"] = "pending_review"
    score: float = 0.0
    checks: List[VerificationCheck] = Field(default_factory=list)
    article_id: Optional[str] = None
    resolved_by: Optional[str] = None
    reviewer: Optional[str] = None
    review_note: Optional[str] = None
    verified_by: Optional[str] = None
    verified_at: Optional[str] = None
    # raw numbers behind the checks
    coverage: Dict[str, Any] = Field(default_factory=dict)    # pending, answered_citing, conf_before, conf_after
    probes: List[Dict[str, Any]] = Field(default_factory=list)  # [{text, answered, cites_article, confidence}]
    conflicts: List[str] = Field(default_factory=list)        # conflicting SOP ids
    monitoring: Dict[str, int] = Field(default_factory=lambda: {
        "later_questions": 0, "answered": 0, "regaps": 0, "helpful_votes": 0, "unhelpful_votes": 0,
    })


GapStatus = Literal["open", "escalated", "pending_review", "resolved", "reopened"]
UNRESOLVED_STATUSES = ("open", "escalated", "reopened")


class GapCluster(BaseModel):
    id: str
    label: str
    category: str
    question_ids: List[str] = Field(default_factory=list)
    count: int = 0
    status: GapStatus = "open"
    first_seen: str
    last_seen: str
    sample_questions: List[str] = Field(default_factory=list)
    proposed_sop: Optional[ProposedSOP] = None
    resolution: Optional[str] = None
    est_hours_saved: float = 0.0
    # ownership & SLA
    owner: Optional[Owner] = None
    assigned_at: Optional[str] = None
    sla_due: Optional[str] = None
    resolved_by: Optional[str] = None
    resolved_at: Optional[str] = None
    time_to_resolve_hours: Optional[float] = None  # demo-clock hours, assigned -> SME answer
    reopened_count: int = 0
    article_id: Optional[str] = None
    verification: Optional[Verification] = None

    @computed_field  # type: ignore[misc]
    @property
    def overdue(self) -> bool:
        """Unanswered past the owner's SLA (pending_review/resolved are never overdue)."""
        return self.status in UNRESOLVED_STATUSES and self.sla_due is not None and clock.utcnow() > clock.parse(self.sla_due)

    @computed_field  # type: ignore[misc]
    @property
    def sla_remaining_hours(self) -> Optional[float]:
        """Demo-clock hours until the SLA is due (negative = overdue). None once answered."""
        if self.status not in UNRESOLVED_STATUSES or not self.assigned_at or not self.owner:
            return None
        return round(self.owner.sla_hours - clock.sla_hours_between(self.assigned_at), 1)


class KBArticle(BaseModel):
    id: str
    title: str
    category: str
    body: str
    source: Literal["seed", "sme_learned"] = "seed"
    created_at: str
    status: Literal["verified", "provisional", "rejected"] = "verified"
    owner: Optional[str] = None
    qc_incorrect: int = 0      # human QC audits that marked an answer citing this SOP incorrect
    quarantined: bool = False  # failed the guardrail scan: kept out of retrieval until approved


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
    resolved_by: Optional[str] = Field(default=None, max_length=200)


class ReviewRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=200)
    approve: bool
    note: Optional[str] = Field(default=None, max_length=2000)


class FeedbackRequest(BaseModel):
    helpful: bool
    note: Optional[str] = Field(default=None, max_length=1000)


class QCReviewRequest(BaseModel):
    verdict: Literal["correct", "incorrect"]
    reviewer: str = Field(min_length=1, max_length=200)
    note: Optional[str] = Field(default=None, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: Optional[str] = Field(default=None, max_length=100)
    case_id: Optional[str] = Field(default=None, max_length=100)


class ChatResponse(BaseModel):
    reply_type: Literal["answer", "help", "smalltalk"]
    question: Optional[Question] = None
    message: str
    suggestions: List[str] = Field(default_factory=list)
    session_id: Optional[str] = None
    case_id: Optional[str] = None


class SimStartRequest(BaseModel):
    interval_sec: Optional[float] = None


class ResolveResponse(BaseModel):
    cluster: GapCluster
    article: KBArticle
    reanswered: List[Question]
    trace: List[AgentStep] = Field(default_factory=list)  # Curator + Verifier steps


class ReviewResponse(BaseModel):
    cluster: GapCluster
    article: KBArticle


Question.model_rebuild()
