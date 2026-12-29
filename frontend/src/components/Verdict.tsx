import { useState } from "react";
import type { LucideIcon } from "lucide-react";
import {
  ArrowUpRight, Ban, ChevronDown, CircleCheck, CirclePause, CircleX, Hand, PackageX, Search, ShieldCheck,
  ShieldExclamationPoint, ShieldX, ThumbsDown, ThumbsUp, TriangleExclamationPoint, UserCheck,
} from "lucide-react";
import type { ActionPlan, QCResult, Question, Severity, Verdict } from "../types";
import { fmtClock, frac } from "../util";

export const VERDICT_META: Record<Verdict, { tone: string; icon: LucideIcon; label: string }> = {
  warn: { tone: "warn", icon: TriangleExclamationPoint, label: "Warn" },
  remove_listing: { tone: "warn", icon: PackageX, label: "Remove listing" },
  suspend: { tone: "danger", icon: CirclePause, label: "Suspend" },
  ban: { tone: "danger", icon: Ban, label: "Ban" },
  blocked: { tone: "danger", icon: ShieldX, label: "Blocked" },
  escalate: { tone: "escalate", icon: ArrowUpRight, label: "Escalate" },
  human_review: { tone: "escalate", icon: UserCheck, label: "Human review" },
  investigate: { tone: "escalate", icon: Search, label: "Investigate" },
  hold_no_sop: { tone: "hold", icon: Hand, label: "Hold" },
  no_action: { tone: "ok", icon: CircleCheck, label: "No action" },
};

const SEV_LEVEL: Record<Severity, number> = { low: 1, med: 2, high: 3, critical: 4 };

export function SeverityMeter({ severity }: { severity: Severity }) {
  const n = SEV_LEVEL[severity] || 1;
  return (
    <span className="sev" aria-label={`Severity ${severity}`} title={`Severity ${severity}`}>
      <span className="sev-bars" aria-hidden>{[1, 2, 3, 4].map((i) => <i key={i} className={i <= n ? "on" : ""} />)}</span>
      <span className="micro">SEV {severity === "med" ? "MED" : severity.toUpperCase()}</span>
    </span>
  );
}

/** Compact verdict line used in feed cards, trace and tables. */
export function VerdictTag({ plan, size = "sm" }: { plan?: ActionPlan | null; size?: "sm" | "xs" }) {
  if (!plan) return null;
  const m = VERDICT_META[plan.verdict] || VERDICT_META.investigate;
  const Icon = m.icon;
  return (
    <span className={`vtag tone-${m.tone} vtag-${size}`} title={`${plan.headline} · severity ${plan.severity}`}>
      <Icon size={size === "xs" ? 12 : 14} strokeWidth={2} aria-hidden />
      <span>{plan.headline}</span>
    </span>
  );
}

export function QCStamp({ qc, compact = false }: { qc?: QCResult | null; compact?: boolean }) {
  const [open, setOpen] = useState(false);
  if (!qc) return null;
  const pass = qc.status === "pass";
  const passed = qc.checks.filter((c) => c.passed).length;
  const Icon = pass ? ShieldCheck : ShieldExclamationPoint;
  if (compact) {
    return (
      <span className={`qcmini ${pass ? "tone-ok" : "tone-warn"}`} title={`Automated QC ${passed}/${qc.checks.length}`}>
        <Icon size={12} aria-hidden /> QC {pass ? "PASS" : "FLAGGED"}
      </span>
    );
  }
  return (
    <div className={`qcstamp ${pass ? "tone-ok" : "tone-warn"}`}>
      <button className="qcstamp-head" onClick={() => setOpen(!open)} aria-expanded={open} aria-label="Show QC checks">
        <span className="qcbadge"><Icon size={14} aria-hidden /> QC {pass ? "PASS" : "FLAGGED"}</span>
        <span className="micro muted">{passed}/{qc.checks.length} automated checks</span>
        <ChevronDown size={14} className={`chev ${open ? "open" : ""}`} aria-hidden />
      </button>
      {open && (
        <ul className="qcchecks">
          {qc.checks.map((c) => (
            <li key={c.name} className={c.passed ? "ok" : "bad"}>
              {c.passed ? <CircleCheck size={13} aria-hidden /> : <CircleX size={13} aria-hidden />}
              <b>{c.name}</b><span>{c.detail}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

type Props = {
  q: Question;
  onFeedback?: (id: string, helpful: boolean) => Promise<void>;
  onFollowUp?: (text: string) => void;
  suggestions?: string[];
  compact?: boolean;
  children?: React.ReactNode; // e.g. trace disclosure
};

/** The signature component: verdict bar, do-this-now, don't, why, QC stamp, follow-ups, feedback. */
export function ActionVerdict({ q, onFeedback, onFollowUp, suggestions, compact = false, children }: Props) {
  const plan = q.action_plan;
  const [voted, setVoted] = useState<null | boolean>(null);
  if (!plan) {
    return <div className="av av-plain"><p className="av-why">{q.answer}</p></div>;
  }
  const m = VERDICT_META[plan.verdict] || VERDICT_META.investigate;
  const Icon = m.icon;
  const conf = q.status === "blocked" ? null : frac(q.confidence);
  const vote = async (helpful: boolean) => {
    if (!onFeedback) return;
    try { await onFeedback(q.id, helpful); setVoted(helpful); } catch { /* parent toasts */ }
  };
  return (
    <article className={`av tone-${m.tone} ${compact ? "av-compact" : ""}`} aria-label={`Action verdict: ${plan.headline}`}>
      <header className="av-bar">
        <span className="av-icon" aria-hidden><Icon size={compact ? 16 : 18} strokeWidth={2} /></span>
        <div className="av-head">
          <div className="av-headline">{plan.headline}</div>
          <div className="av-sub">
            <SeverityMeter severity={plan.severity} />
            {conf !== null && (
              <span className="conf" title={`Confidence ${Math.round(conf * 100)}%`}>
                <span className="micro">CONF</span>
                <span className="conf-track" aria-hidden><span style={{ width: `${conf * 100}%` }} /></span>
                <span className="num">{Math.round(conf * 100)}%</span>
              </span>
            )}
          </div>
        </div>
        <div className="av-pills">
          {plan.sop_refs.slice(0, 3).map((id) => <span key={id} className="sop-pill">{id}</span>)}
        </div>
      </header>

      <section className="av-sec">
        <h4 className="micro">Do this now</h4>
        <ol className="av-steps">
          {plan.steps.map((s, i) => <li key={i}><span className="num">{String(i + 1).padStart(2, "0")}</span><span>{s}</span></li>)}
        </ol>
      </section>

      {plan.owner && (
        <div className="av-owner">
          <span className="micro">Gap owner</span>
          <b>{plan.owner.name}</b><span className="muted">{plan.owner.team}</span>
          {plan.sla_due && <><span className="micro">Guidance due</span><span className="num">{fmtClock(plan.sla_due)}</span></>}
        </div>
      )}

      {plan.dont.length > 0 && (
        <section className="av-sec av-dont">
          <h4 className="micro">Don't</h4>
          <ul>{plan.dont.map((d, i) => <li key={i}><CircleX size={13} aria-hidden />{d}</li>)}</ul>
        </section>
      )}

      {!compact && (
        <section className="av-sec">
          <h4 className="micro">Why</h4>
          <p className="av-why">{plan.rationale}</p>
        </section>
      )}

      <footer className="av-foot">
        <QCStamp qc={q.qc} />
        {onFeedback && q.status !== "blocked" && (
          <div className="fb" role="group" aria-label="Rate this answer">
            <span className="micro muted">{voted === null ? "Useful for your case?" : "Thanks, logged"}</span>
            <button className={`icon-btn ${voted === true ? "on" : ""}`} onClick={() => void vote(true)} aria-label="Helpful" title="Helpful">
              <ThumbsUp size={14} aria-hidden /><span className="num">{q.feedback?.helpful_votes ?? 0}</span>
            </button>
            <button className={`icon-btn ${voted === false ? "on" : ""}`} onClick={() => void vote(false)} aria-label="Not helpful" title="Not helpful">
              <ThumbsDown size={14} aria-hidden /><span className="num">{q.feedback?.unhelpful_votes ?? 0}</span>
            </button>
          </div>
        )}
      </footer>
      {children}
      {suggestions && suggestions.length > 0 && onFollowUp && (
        <div className="followups">
          {suggestions.map((s) => <button key={s} className="chip-btn" onClick={() => onFollowUp(s)}>{s}</button>)}
        </div>
      )}
    </article>
  );
}
