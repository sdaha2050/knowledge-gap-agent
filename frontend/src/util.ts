import type { QuestionStatus } from "./types";

export const CATEGORY_LABEL: Record<string, string> = {
  enforcement_action: "Enforcement action",
  abuse_detection: "Abuse detection",
  sop_lookup: "SOP lookup",
  evidence_threshold: "Evidence threshold",
  escalation_path: "Escalation path",
  policy_ambiguity: "Policy ambiguity",
};
export const catLabel = (c: string) =>
  CATEGORY_LABEL[c] || (c ? c.replace(/_/g, " ").replace(/^\w/, (m) => m.toUpperCase()) : "Unclassified");

export const STATUS_META: Record<QuestionStatus, { label: string; cls: string }> = {
  answered: { label: "Answered", cls: "st-answered" },
  needs_human: { label: "Needs human", cls: "st-human" },
  gap: { label: "Knowledge gap", cls: "st-gap" },
  blocked: { label: "Blocked", cls: "st-blocked" },
  processing: { label: "Processing…", cls: "st-processing" },
};

/** Accepts 0..1 fractions or 0..100 percents. */
export const pct = (v: number | undefined | null, digits = 0) => {
  if (v === undefined || v === null || Number.isNaN(v)) return "—";
  const p = v > 1 ? v : v * 100;
  return `${p.toFixed(digits)}%`;
};
export const frac = (v: number | undefined | null) => {
  if (v === undefined || v === null || Number.isNaN(v)) return 0;
  return Math.max(0, Math.min(1, v > 1 ? v / 100 : v));
};

export const timeAgo = (iso: string) => {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return new Date(t).toLocaleDateString();
};

/** "IntakeAgent" / "intake" / "Intake Agent" -> "intake" */
export const agentKey = (name: string) => name.toLowerCase().replace(/agent/g, "").replace(/[^a-z]/g, "");

export const AGENT_INFO: Record<string, { label: string; role: string }> = {
  intake: { label: "Intake", role: "Normalize text, extract entities, redact PII" },
  classifier: { label: "Classifier", role: "Assign category + urgency" },
  retriever: { label: "Retriever", role: "RAG search over the SOP knowledge base" },
  drafter: { label: "Drafter", role: "Draft a cited answer + confidence" },
  guardrail: { label: "Guardrail", role: "PII, citations, irreversible actions, injection" },
  evaluator: { label: "Evaluator", role: "Score groundedness, relevance, citations" },
  gapdetector: { label: "Gap Detector", role: "Low confidence? Cluster recurring gaps" },
  curator: { label: "Curator", role: "Draft SOP for SMEs, learn their answers" },
};
