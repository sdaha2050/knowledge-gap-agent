import { useState } from "react";
import type { AgentStep, Question } from "../types";
import { PIPELINE } from "../types";
import { AGENT_INFO, STATUS_META, agentKey, catLabel, frac, pct } from "../util";

type Props = { q: Question | null; following: boolean; onFeedback?: (id: string, helpful: boolean) => Promise<void> };

export function Trace({ q, following, onFeedback }: Props) {
  if (!q) {
    return (
      <section className="panel trace">
        <div className="panel-head"><h2><span className="step-num">2</span> Agent Trace</h2></div>
        <div className="empty">Select a question to see how the agents handled it.</div>
      </section>
    );
  }
  const byKey = new Map<string, AgentStep>();
  for (const s of q.trace || []) byKey.set(agentKey(s.agent), s);
  const known = new Set(PIPELINE.map(agentKey));
  const extras = (q.trace || []).filter((s) => !known.has(agentKey(s.agent)));
  const processing = q.status === "processing";
  const firstMissing = PIPELINE.findIndex((a) => !byKey.has(agentKey(a)));
  const totalMs = (q.trace || []).reduce((s, x) => s + (x.ms || 0), 0);
  const m = STATUS_META[q.status] || STATUS_META.processing;
  const g = q.guardrail || { verdict: "pass", reasons: [] };

  return (
    <section className="panel trace">
      <div className="panel-head">
        <h2><span className="step-num">2</span> Agent Trace</h2>
        <span className="muted small">{following ? "following latest" : "pinned"} · {totalMs} ms total</span>
      </div>
      <div className="trace-q">
        <div className="muted small">{q.investigator} · {q.case_id} · {catLabel(q.category)} · urgency {q.urgency}</div>
        <div className="trace-qtext">“{q.text}”</div>
      </div>

      <ol className="pipeline">
        {PIPELINE.map((name, i) => {
          const key = agentKey(name);
          const info = AGENT_INFO[key] || { label: name, role: "" };
          const s = byKey.get(key);
          const state = s ? `ps-${s.status}` : processing && i === firstMissing ? "ps-running" : processing ? "ps-pending" : "ps-skipped";
          return (
            <li key={name} className={`pstep ${state}`}>
              <div className="pnode">{i + 1}</div>
              <div className="pbody">
                <div className="prow">
                  <span className="pname">{info.label}</span>
                  <span className="prole">{info.role}</span>
                  {s && <span className="pms">{s.ms} ms</span>}
                </div>
                <div className="psummary">
                  {s ? s.summary : state === "ps-running" ? "working…" : state === "ps-pending" ? "waiting" : "not run"}
                </div>
              </div>
            </li>
          );
        })}
        {extras.map((s, i) => (
          <li key={`x${i}`} className={`pstep ps-${s.status}`}>
            <div className="pnode">+</div>
            <div className="pbody">
              <div className="prow"><span className="pname">{s.agent}</span><span className="pms">{s.ms} ms</span></div>
              <div className="psummary">{s.summary}</div>
            </div>
          </li>
        ))}
      </ol>

      {!processing && (
        <div className="result">
          <div className="result-head">
            <span className={`status ${m.cls}`}>{m.label}</span>
            <span className="muted small">confidence {pct(q.confidence)}</span>
          </div>
          {q.answer && <div className="answer">{q.answer}</div>}
          {q.status === "answered" && onFeedback && <FeedbackBar q={q} onFeedback={onFeedback} />}
          <div className="result-grid">
            <div>
              <h4>Citations</h4>
              {q.citations?.length ? (
                <ul className="cites">
                  {q.citations.map((c) => (
                    <li key={c.id}>
                      <span className="sop-id">{c.id}</span>
                      <span className="cite-title">{c.title}</span>
                      <span className="cite-score" title="retrieval score">{c.score.toFixed(2)}</span>
                    </li>
                  ))}
                </ul>
              ) : <div className="muted small">No citations</div>}
            </div>
            <div>
              <h4>Guardrail</h4>
              <span className={`verdict v-${g.verdict}`}>{g.verdict === "pass" ? "PASS" : g.verdict === "block" ? "BLOCKED" : "NEEDS HUMAN"}</span>
              {g.reasons?.length > 0 && <ul className="reasons">{g.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}
            </div>
          </div>
          {q.eval && (
            <div>
              <h4>Self-evaluation</h4>
              <div className="evals-row">
                <Meter label="Groundedness" v={q.eval.groundedness} />
                <Meter label="Relevance" v={q.eval.relevance} />
                <Meter label="Overall" v={q.eval.overall} />
                <span className={`flag ${q.eval.citation_present ? "ok" : "bad"}`}>{q.eval.citation_present ? "✓" : "✗"} citation</span>
                <span className={`flag ${q.eval.guardrail_pass ? "ok" : "bad"}`}>{q.eval.guardrail_pass ? "✓" : "✗"} guardrail</span>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function Meter({ label, v }: { label: string; v: number }) {
  const f = frac(v);
  return (
    <div className="meter">
      <div className="meter-label">{label} <b>{Math.round(f * 100)}%</b></div>
      <div className="meter-track"><div className="meter-fill" style={{ width: `${f * 100}%` }} /></div>
    </div>
  );
}

function FeedbackBar({ q, onFeedback }: { q: Question; onFeedback: (id: string, helpful: boolean) => Promise<void> }) {
  const [sent, setSent] = useState<string | null>(null);
  const fb = q.feedback || { helpful_votes: 0, unhelpful_votes: 0 };
  const vote = async (helpful: boolean) => {
    try { await onFeedback(q.id, helpful); setSent(q.id); } catch { /* toast handled by parent */ }
  };
  return (
    <div className="feedback-bar">
      <span className="muted small">Was this answer helpful for your case?</span>
      <button className="btn btn-sm fb-up" onClick={() => void vote(true)} aria-label="Helpful">👍 {fb.helpful_votes}</button>
      <button className="btn btn-sm fb-down" onClick={() => void vote(false)} aria-label="Not helpful">👎 {fb.unhelpful_votes}</button>
      {sent === q.id && <span className="small fb-thanks">Thanks — feedback feeds post-resolution monitoring.</span>}
    </div>
  );
}
