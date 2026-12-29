import type { LucideIcon } from "lucide-react";
import {
  BadgeCheck, BookOpen, CircleDashed, FileText, Gauge, Inbox, ListChecks, PenLine, ScanSearch, ShieldCheck, Tags,
} from "lucide-react";
import type { AgentStep, Question } from "../types";
import { PIPELINE } from "../types";
import { AGENT_INFO, agentKey, catLabel, frac } from "../util";
import { ActionVerdict } from "./Verdict";

export const AGENT_ICON: Record<string, LucideIcon> = {
  intake: Inbox, classifier: Tags, retriever: ScanSearch, drafter: PenLine, guardrail: ShieldCheck,
  evaluator: Gauge, gapdetector: CircleDashed, curator: BookOpen, actionplanner: ListChecks, verifier: BadgeCheck,
};

/** Agent pipeline: icon tiles on a hairline rail, filled in as agent_step events stream in. */
export function Pipeline({ q, dense = false }: { q: Question; dense?: boolean }) {
  const byKey = new Map<string, AgentStep>();
  for (const s of q.trace || []) byKey.set(agentKey(s.agent), s);
  const known = new Set(PIPELINE.map(agentKey));
  const extras = (q.trace || []).filter((s) => !known.has(agentKey(s.agent)));
  const processing = q.status === "processing";
  const firstMissing = PIPELINE.findIndex((a) => !byKey.has(agentKey(a)));
  return (
    <ol className={`pipe ${dense ? "pipe-dense" : ""}`}>
      {PIPELINE.map((name, i) => {
        const key = agentKey(name);
        const info = AGENT_INFO[key] || { label: name, role: "" };
        const Icon = AGENT_ICON[key] || FileText;
        const s = byKey.get(key);
        const state = s ? `ps-${s.status}` : processing && i === firstMissing ? "ps-running" : processing ? "ps-pending" : "ps-skipped";
        return (
          <li key={name} className={`pstep ${state}`} style={{ animationDelay: `${i * 60}ms` }}>
            <span className="ptile" aria-hidden><Icon size={14} strokeWidth={1.75} /></span>
            <div className="pbody">
              <div className="prow">
                <span className="pname">{info.label}</span>
                {!dense && <span className="prole">{info.role}</span>}
                <span className="grow" />
                {s && <span className="pms num">{s.ms} ms</span>}
              </div>
              <div className="psummary">{s ? s.summary : state === "ps-running" ? "working…" : state === "ps-pending" ? "queued" : "not run"}</div>
            </div>
          </li>
        );
      })}
      {extras.map((s, i) => {
        const Icon = AGENT_ICON[agentKey(s.agent)] || FileText;
        return (
          <li key={`x${i}`} className={`pstep ps-${s.status}`}>
            <span className="ptile" aria-hidden><Icon size={14} strokeWidth={1.75} /></span>
            <div className="pbody">
              <div className="prow"><span className="pname">{AGENT_INFO[agentKey(s.agent)]?.label || s.agent}</span><span className="grow" /><span className="pms num">{s.ms} ms</span></div>
              <div className="psummary">{s.summary}</div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

type Props = { q: Question | null; following: boolean; onFeedback?: (id: string, helpful: boolean) => Promise<void> };

export function Trace({ q, following, onFeedback }: Props) {
  if (!q) {
    return (
      <section className="panel" aria-labelledby="trace-h">
        <div className="panel-head"><h2 id="trace-h" className="micro">Agent trace</h2></div>
        <div className="empty">Select a question to see how the agents handled it.</div>
      </section>
    );
  }
  const totalMs = (q.trace || []).reduce((s, x) => s + (x.ms || 0), 0);
  const g = q.guardrail || { verdict: "pass", reasons: [] };
  const processing = q.status === "processing";
  return (
    <section className="panel" aria-labelledby="trace-h">
      <div className="panel-head">
        <h2 id="trace-h" className="micro">Agent trace</h2>
        <span className="micro muted">{following ? "following latest" : "pinned"}</span>
        <span className="grow" />
        <span className="micro muted num">{totalMs} ms</span>
      </div>
      <div className="panel-body">
        <div className="trace-q">
          <div className="micro muted">{q.investigator} · <span className="mono">{q.case_id}</span> · {catLabel(q.category)} · urgency {q.urgency}</div>
          <p className="trace-qtext">{q.text}</p>
        </div>
        {!processing && <ActionVerdict q={q} onFeedback={q.status === "answered" ? onFeedback : undefined} compact />}
        <h3 className="micro sub-h">Pipeline</h3>
        <Pipeline q={q} />
        {!processing && (
          <div className="trace-facts">
            <div>
              <h3 className="micro sub-h">Citations</h3>
              {q.citations?.length ? (
                <ul className="cites">
                  {q.citations.map((c) => (
                    <li key={c.id}><span className="sop-pill">{c.id}</span><span className="cite-title">{c.title}</span><span className="num muted">{c.score.toFixed(2)}</span></li>
                  ))}
                </ul>
              ) : <div className="muted small">No citations</div>}
            </div>
            <div>
              <h3 className="micro sub-h">Guardrail</h3>
              <span className={`gpill g-${g.verdict}`}>{g.verdict === "pass" ? "PASS" : g.verdict === "block" ? "BLOCKED" : "NEEDS HUMAN"}</span>
              {g.reasons?.length > 0 && <ul className="reasons">{g.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}
            </div>
            {q.eval && (
              <div className="span2">
                <h3 className="micro sub-h">Self-evaluation</h3>
                <div className="evals-row">
                  <Meter label="Grounded" v={q.eval.groundedness} />
                  <Meter label="Relevance" v={q.eval.relevance} />
                  <Meter label="Overall" v={q.eval.overall} />
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

export function Meter({ label, v }: { label: string; v: number }) {
  const f = frac(v);
  return (
    <div className="meter">
      <div className="meter-label"><span className="micro">{label}</span><span className="num">{Math.round(f * 100)}%</span></div>
      <div className="meter-track"><div className="meter-fill" style={{ width: `${f * 100}%` }} /></div>
    </div>
  );
}
