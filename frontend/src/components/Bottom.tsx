import { useState } from "react";
import type { EvalSummary, KBArticle, Question } from "../types";
import { catLabel, frac, timeAgo } from "../util";
import { Analysis } from "./Analysis";

type Props = { kb: KBArticle[]; evals: EvalSummary | null; questions: Question[]; highlightKb: string | null; analysisTick: number };

export function Bottom({ kb, evals, questions, highlightKb, analysisTick }: Props) {
  const [tab, setTab] = useState<"analysis" | "kb" | "evals">("analysis");
  const learned = kb.filter((a) => a.source === "sme_learned" && a.status !== "rejected").length;
  return (
    <section className={`panel bottom ${tab === "analysis" ? "bottom-analysis" : ""}`} id="analysis">
      <div className="tabs">
        <button className={`tab-main ${tab === "analysis" ? "active" : ""}`} onClick={() => setTab("analysis")}>
          <span className="step-num">4</span> Analysis <span className="tab-sub">top questions · gaps · owners · verification</span>
        </button>
        <button className={tab === "evals" ? "active" : ""} onClick={() => setTab("evals")}>Evals</button>
        <button className={tab === "kb" ? "active" : ""} onClick={() => setTab("kb")}>
          Knowledge Base <span className="tab-count">{kb.length}</span>
          {learned > 0 && <span className="tab-count learned">+{learned} learned</span>}
        </button>
      </div>
      {tab === "analysis" && <Analysis tick={analysisTick} />}
      {tab === "kb" && <KbList kb={kb} highlight={highlightKb} />}
      {tab === "evals" && <EvalCharts evals={evals} questions={questions} />}
    </section>
  );
}

function KbList({ kb, highlight }: { kb: KBArticle[]; highlight: string | null }) {
  const sorted = [...kb].sort((a, b) => (a.source === b.source ? a.id.localeCompare(b.id) : a.source === "sme_learned" ? -1 : 1));
  if (!kb.length) return <div className="empty">Knowledge base not loaded yet.</div>;
  return (
    <div className="kb-grid">
      {sorted.map((a) => (
        <div key={a.id} className={`kb-card ${a.source === "sme_learned" ? "kb-learned" : ""} ${a.status === "rejected" ? "kb-rejected" : ""} ${a.status === "provisional" ? "kb-provisional" : ""} ${a.id === highlight ? "flash" : ""}`}>
          <div className="kb-top">
            <span className="sop-id">{a.id}</span>
            <span className="kb-badges">
              <span className={`src ${a.source === "sme_learned" ? "src-learned" : "src-seed"}`}>{a.source === "sme_learned" ? "SME learned" : "seed"}</span>
              {a.status && <span className={`src kbs-${a.status}`}>{a.status}{a.quarantined ? " · quarantined" : ""}</span>}
            </span>
          </div>
          <div className="kb-title">{a.title}</div>
          <div className="muted small">{catLabel(a.category)}{a.source === "sme_learned" ? ` · ${timeAgo(a.created_at)}` : ""}{a.owner ? ` · owner ${a.owner}` : ""}</div>
          <div className="kb-body">{a.body}</div>
        </div>
      ))}
    </div>
  );
}

function EvalCharts({ evals, questions }: { evals: EvalSummary | null; questions: Question[] }) {
  const by = evals?.by_category || {};
  const entries = Object.entries(by).sort((a, b) => b[1] - a[1]);
  const isScore = entries.length > 0 && entries.every(([, v]) => v <= 1);
  const max = Math.max(1e-9, ...entries.map(([, v]) => v));

  // Locally computed quality per category from the questions we have loaded.
  const done = questions.filter((q) => q.status !== "processing");
  const cats = new Map<string, { n: number; answered: number; overall: number }>();
  for (const q of done) {
    const c = cats.get(q.category) || { n: 0, answered: 0, overall: 0 };
    c.n++; if (q.status === "answered") c.answered++; c.overall += q.eval?.overall ?? 0;
    cats.set(q.category, c);
  }
  const local = [...cats.entries()].sort((a, b) => b[1].n - a[1].n);

  return (
    <div className="charts">
      <div className="chart">
        <h4>{isScore ? "Eval score by category" : "Questions by category"} <span className="muted small">(from /api/evals)</span></h4>
        {entries.length === 0 && <div className="empty">No data yet.</div>}
        {entries.map(([k, v]) => (
          <div key={k} className="bar-row">
            <span className="bar-label">{catLabel(k)}</span>
            <div className="bar-track"><div className={`bar-fill cat-bg-${k}`} style={{ width: `${(isScore ? frac(v) : v / max) * 100}%` }} /></div>
            <span className="bar-val">{isScore ? `${Math.round(frac(v) * 100)}%` : v}</span>
          </div>
        ))}
      </div>
      <div className="chart">
        <h4>Auto-answer rate &amp; eval quality <span className="muted small">(last {done.length} questions)</span></h4>
        {local.length === 0 && <div className="empty">No data yet.</div>}
        {local.map(([k, c]) => {
          const rate = c.answered / c.n;
          const q = c.overall / c.n;
          return (
            <div key={k} className="bar-row two">
              <span className="bar-label">{catLabel(k)}</span>
              <div className="bar-stack">
                <div className="bar-track" title={`Auto-answered ${Math.round(rate * 100)}%`}><div className="bar-fill fill-good" style={{ width: `${rate * 100}%` }} /></div>
                <div className="bar-track thin" title={`Avg eval ${Math.round(frac(q) * 100)}%`}><div className="bar-fill fill-eval" style={{ width: `${frac(q) * 100}%` }} /></div>
              </div>
              <span className="bar-val">{Math.round(rate * 100)}% <span className="muted">/ {Math.round(frac(q) * 100)}%</span></span>
            </div>
          );
        })}
        {local.length > 0 && <div className="legend small"><span className="lg lg-good" /> auto-answered <span className="lg lg-eval" /> avg eval score</div>}
      </div>
    </div>
  );
}
