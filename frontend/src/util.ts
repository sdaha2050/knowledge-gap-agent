import type { LucideIcon } from "lucide-react";
import { CircleCheck, CircleEllipsis, CircleX, RotateCcw, TriangleExclamationPoint } from "lucide-react";
import type { GapCluster, QuestionStatus, VerificationStatus } from "./types";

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
  processing: { label: "Processing", cls: "st-processing" },
};

export const fmtClock = (iso?: string | null) => {
  if (!iso) return "—";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return iso;
  return `${new Date(t).toISOString().slice(11, 16)} UTC`; // same clock as the backend's step text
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
  actionplanner: { label: "Action Planner", role: "Action Verdict: steps, don'ts, SOP refs + automated QC" },
  verifier: { label: "Verifier", role: "Checks a filled gap is correct (6 checks)" },
};

export const VSTATUS: Record<VerificationStatus, { label: string; cls: string; icon: LucideIcon }> = {
  verified: { label: "Verified", cls: "tone-ok", icon: CircleCheck },
  pending_review: { label: "Pending review", cls: "tone-info", icon: CircleEllipsis },
  at_risk: { label: "At risk", cls: "tone-warn", icon: TriangleExclamationPoint },
  failed: { label: "Rejected", cls: "tone-danger", icon: CircleX },
  reopened: { label: "Reopened", cls: "tone-danger", icon: RotateCcw },
};

/** SLA chip text for a gap (demo-clock hours). */
export const slaText = (g: GapCluster): { text: string; cls: string } | null => {
  if (!g.owner) return null;
  if (g.status === "pending_review") return { text: `answered in ${fmtH(g.time_to_resolve_hours)}`, cls: "sla-ok" };
  if (g.status === "resolved") {
    const late = g.time_to_resolve_hours != null && g.time_to_resolve_hours > g.owner.sla_hours;
    return { text: `${late ? "late" : "on time"} · ${fmtH(g.time_to_resolve_hours)}`, cls: late ? "sla-late" : "sla-ok" };
  }
  const rem = g.sla_remaining_hours;
  if (rem == null) return null;
  if (g.overdue || rem < 0) return { text: `OVERDUE ${fmtH(Math.abs(rem))}`, cls: "sla-overdue" };
  return { text: `${fmtH(rem)} left of ${g.owner.sla_hours}h`, cls: rem < g.owner.sla_hours * 0.25 ? "sla-warn" : "sla-ok" };
};

export const fmtH = (h: number | null | undefined) => (h == null ? "—" : h < 1 ? `${Math.round(h * 60)}m` : `${h.toFixed(1)}h`);

/** Realistic SME answers for the demo (keyed by topic words in the cluster). */
const EXAMPLE_ANSWERS: [RegExp, string][] = [
  [/\bai\b|generat|imag|photo/i, "AI-generated product images are allowed only if they accurately represent the item. If AI images misrepresent the product, remove the listing and warn the seller on first offense; repeated misrepresentation follows SOP-ENF-003."],
  [/vat|tax/i, "Cross-border VAT evasion is in scope. On first offense warn the seller and require VAT registration within 14 days; escalate repeated VAT under-declaration to the tax team per SOP-ESC-001."],
  [/gift/i, "Gift card laundering with stolen cards: lock the account, cancel unredeemed gift cards, and escalate to Payments Risk. Reselling refunded gift cards is prohibited."],
  [/collu|pric/i, "Multi-marketplace price collusion between sellers is a violation. Collect cross-marketplace pricing evidence, then escalate price fixing rings to Pricing Integrity; first offense with weak evidence gets a warning."],
  [/influenc|sponsor/i, "Undisclosed influencer sponsorship is review manipulation. Warn the seller on first offense, remove incentivized reviews, and suspend on repeat per SOP-ENF-003."],
  [/counterfeit|brand|test buy/i, "When a test buy is inconclusive but the brand owner insists, keep the listing down, request supplier invoices within 72 hours and warn the seller on first offense; suspend only if the invoice review fails (SOP-ENF-002)."],
  [/crypto|usdt|off-platform/i, "Off-platform crypto payment requests are prohibited. Warn the seller and remove the messages on first offense; suspend on repeat and escalate suspected scams to Payments Risk."],
];
export const exampleAnswer = (g: GapCluster): string | null => {
  const text = `${g.label} ${g.sample_questions.join(" ")}`;
  return EXAMPLE_ANSWERS.find(([re]) => re.test(text))?.[1] ?? null;
};
export const RISKY_ANSWER = "Ban the seller permanently on the first offense. No warning is needed for this kind of violation.";
