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
};

export type GapCluster = {
  id: string;
  label: string;
  category: string;
  question_ids: string[];
  count: number;
  status: "open" | "escalated" | "resolved";
  first_seen: string;
  last_seen: string;
  sample_questions: string[];
  proposed_sop?: { title: string; body: string };
  resolution?: string;
  est_hours_saved: number; // count * 4h avg SIM wait
};

export type KBArticle = {
  id: string;
  title: string;
  category: string;
  body: string;
  source: "seed" | "sme_learned";
  created_at: string;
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
export type ResolveResponse = { cluster: GapCluster; article: KBArticle; reanswered: Question[] };

export type AgentStepEvent = { question_id: string; step: AgentStep };

export type StreamEventMap = {
  question_received: Question;
  agent_step: AgentStepEvent;
  question_done: Question;
  gap_updated: GapCluster;
  kb_updated: KBArticle;
  evals: EvalSummary;
};
export type StreamEventType = keyof StreamEventMap;

export const STREAM_EVENTS: StreamEventType[] = [
  "question_received",
  "agent_step",
  "question_done",
  "gap_updated",
  "kb_updated",
  "evals",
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
];
