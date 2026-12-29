// Mirrors CONTRACT.md exactly. Do not change without updating the contract.

export type Category =
  | "enforcement_action"
  | "abuse_detection"
  | "sop_lookup"
  | "evidence_threshold"
  | "escalation_path"
  | "policy_ambiguity";

export type AgentStep = {
  agent: string;
  status: "ok" | "warn" | "blocked";
  summary: string;
  ms: number;
  detail?: Record<string, unknown>;
};

export type Citation = { id: string; title: string; score: number };

export type Verdict =
  | "warn" | "suspend" | "ban" | "remove_listing" | "escalate" | "investigate"
  | "hold_no_sop" | "human_review" | "blocked" | "no_action";
export type Severity = "low" | "med" | "high" | "critical";
export type ActionPlan = {
  verdict: Verdict;
  headline: string;
  severity: Severity;
  steps: string[];
  dont: string[];
  rationale: string;
  sop_refs: string[];
  owner?: { name: string; team: string } | null;
  sla_due?: string | null;
  interim?: string | null;
};
export type QCCheck = { name: string; passed: boolean; detail: string };
export type QCResult = { status: "pass" | "flagged"; checks: QCCheck[] };

export type QuestionStatus = "answered" | "needs_human" | "gap" | "blocked" | "processing";

export type Question = {
  id: string;
  text: string;
  investigator: string;
  case_id: string;
  created_at: string;
  category: string;
  urgency: "low" | "med" | "high";
  status: QuestionStatus;
  answer?: string;
  confidence?: number;
  citations: Citation[];
  guardrail: { verdict: "pass" | "block" | "needs_human"; reasons: string[] };
  eval?: {
    groundedness: number;
    relevance: number;
    citation_present: boolean;
    guardrail_pass: boolean;
    overall: number;
  };
  gap_cluster_id?: string;
  trace: AgentStep[];
  action_plan?: ActionPlan | null;
  qc?: QCResult | null;
  feedback?: { helpful_votes: number; unhelpful_votes: number; notes?: string[] };
};

export type Owner = { name: string; team: string; backup: string; sla_hours: number; routed_by?: string };

export type CheckState = "pass" | "fail" | "pending";
export type VerificationCheck = { name: string; passed: boolean; state: CheckState; detail: string };
export type VerificationStatus = "verified" | "pending_review" | "at_risk" | "failed" | "reopened";
export type Probe = { text: string; answered: boolean; cites_article: boolean; confidence: number };
export type Monitoring = { later_questions: number; answered: number; regaps: number; helpful_votes: number; unhelpful_votes: number };

export type Verification = {
  status: VerificationStatus;
  score: number;
  checks: VerificationCheck[];
  article_id?: string | null;
  resolved_by?: string | null;
  reviewer?: string | null;
  review_note?: string | null;
  verified_by?: string | null;
  verified_at?: string | null;
  coverage: { pending?: number; answered_citing?: number; conf_before?: number | null; conf_after?: number | null };
  probes: Probe[];
  conflicts: string[];
  monitoring: Monitoring;
};

export type GapStatus = "open" | "escalated" | "pending_review" | "resolved" | "reopened";

export type GapCluster = {
  id: string;
  label: string;
  category: string;
  question_ids: string[];
  count: number;
  status: GapStatus;
  first_seen: string;
  last_seen: string;
  sample_questions: string[];
  proposed_sop?: { title: string; body: string };
  resolution?: string;
  est_hours_saved: number; // count * 4h avg SIM wait
  owner?: Owner | null;
  assigned_at?: string | null;
  sla_due?: string | null;
  overdue?: boolean;
  sla_remaining_hours?: number | null; // demo-clock hours, negative = overdue
  resolved_by?: string | null;
  resolved_at?: string | null;
  time_to_resolve_hours?: number | null;
  reopened_count?: number;
  article_id?: string | null;
  verification?: Verification | null;
};

export type KBArticle = {
  id: string;
  title: string;
  category: string;
  body: string;
  source: "seed" | "sme_learned";
  created_at: string;
  status?: "verified" | "provisional" | "rejected";
  owner?: string | null;
  quarantined?: boolean;
  qc_incorrect?: number;
};

export type EvalSummary = {
  total: number;
  answered_rate: number;
  avg_confidence: number;
  avg_groundedness: number;
  guardrail_block_rate: number;
  needs_human_rate: number;
  gap_rate: number;
  hours_saved: number;
  by_category: Record<string, number>;
};

export type Health = { status: "ok"; llm: boolean };
export type SimulatorStatus = { running: boolean; interval_sec: number; generated: number };
export type ResolveResponse = { cluster: GapCluster; article: KBArticle; reanswered: Question[]; trace?: AgentStep[] };
export type ReviewResponse = { cluster: GapCluster; article: KBArticle };

// ---- GET /api/analysis ----
export type TopSop = { id: string; title: string; count: number } | null;
export type Topic = {
  id: string; label: string; count: number; category: string;
  answered_rate: number; gap_rate: number; avg_confidence: number; top_sop: TopSop;
  sample_questions: string[]; is_gap: boolean;
  gap_cluster_id?: string | null; gap_status?: GapStatus | null; owner?: { name: string; team: string } | null;
};
export type TopQuestion = {
  text: string; count: number; category: string; latest_status: QuestionStatus; last_asked: string;
  answered_rate: number; gap_rate: number; avg_confidence: number; top_sop: TopSop;
};
export type GapQuestion = {
  id: string; text: string; investigator: string; case_id: string; created_at: string; category: string;
  status: QuestionStatus; confidence?: number | null; cluster_id?: string | null; cluster_label?: string | null;
  cluster_status?: GapStatus | null; owner?: string | null; owner_team?: string | null; overdue: boolean;
};
export type OwnerStats = {
  name: string; team: string; backup: string; sla_hours: number; clusters: number;
  open: number; escalated: number; pending_review: number; resolved: number; reopened: number; overdue: number;
  waiting_questions: number; est_hours_saved: number; avg_time_to_resolve_hours: number | null; on_time_rate: number | null;
};
export type VerificationRow = {
  cluster_id: string; label: string; cluster_status: GapStatus; owner?: string | null; owner_team?: string | null;
  resolved_by?: string | null; reviewer?: string | null; article_id?: string | null;
  status: VerificationStatus; score: number; checks: VerificationCheck[];
  time_to_resolve_hours?: number | null; reopened_count: number;
  coverage: Verification["coverage"]; probes: Probe[]; monitoring: Monitoring; conflicts: string[];
};
export type FeedbackStats = {
  helpful: number; unhelpful: number; rated_questions: number; helpful_rate: number;
  by_category: Record<string, { helpful: number; unhelpful: number; helpful_rate: number }>;
};
export type Analysis = {
  summary: {
    questions: number; distinct_questions: number; gap_questions: number; open_gaps: number; overdue_gaps: number;
    avg_time_to_resolve_hours: number | null; helpful_rate: number; filled: number; verified: number;
    pct_verified: number; reopen_rate: number;
  };
  top_topics: Topic[];
  top_questions: TopQuestion[];
  gap_questions: GapQuestion[];
  owners: OwnerStats[];
  verification: VerificationRow[];
  feedback: FeedbackStats;
  qc?: QCSummary;
};

// ---- Copilot chat ----
export type ChatResponse = {
  reply_type: "answer" | "help" | "smalltalk";
  question?: Question | null;
  message: string;
  suggestions: string[];
  session_id?: string | null;
  case_id?: string | null;
};
export type ChatSamples = Record<string, string[]>;

// ---- Human QC audit (GET /api/qc) ----
export type QCRow = {
  id: string; text: string; investigator: string; case_id: string; created_at: string; category: string;
  status: QuestionStatus; confidence?: number | null; citations: Citation[]; answer?: string | null;
  action_plan?: ActionPlan | null; qc?: QCResult | null; sampled_at: string;
  verdict?: "correct" | "incorrect"; reviewer?: string; note?: string | null; reviewed_at?: string;
};
export type QCSummary = {
  sample_rate: number; eligible: number; sampled: number; pending: number;
  correct: number; incorrect: number; accuracy: number | null;
  by_verdict: Record<string, { correct: number; incorrect: number; accuracy: number }>;
  auto_flagged: number; auto_checked: number; sop_incorrect: Record<string, number>;
  queue?: QCRow[]; reviewed?: QCRow[];
};

export type AgentStepEvent = { question_id: string; step: AgentStep };

export type StreamEventMap = {
  question_received: Question;
  agent_step: AgentStepEvent;
  question_done: Question;
  gap_updated: GapCluster;
  kb_updated: KBArticle;
  evals: EvalSummary;
  qc_updated: QCSummary;
};
export type StreamEventType = keyof StreamEventMap;

export const STREAM_EVENTS: StreamEventType[] = [
  "question_received",
  "agent_step",
  "question_done",
  "gap_updated",
  "kb_updated",
  "evals",
  "qc_updated",
];

export const PIPELINE: string[] = [
  "IntakeAgent",
  "ClassifierAgent",
  "RetrieverAgent",
  "DrafterAgent",
  "GuardrailAgent",
  "EvaluatorAgent",
  "GapDetectorAgent",
  "CuratorAgent",
  "ActionPlannerAgent",
];
