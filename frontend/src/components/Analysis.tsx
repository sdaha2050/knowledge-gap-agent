import { useEffect, useRef, useState, type ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import {
  ChartLine, ChevronDown, ChevronUp, CircleCheck, CircleEllipsis, CircleX, FlaskConical, RefreshCw, Scale, ShieldCheck,
  ThumbsDown, ThumbsUp, UsersRound,
} from "lucide-react";
import { backend } from "../api";
import type { Analysis as AnalysisData, EvalSummary, GapQuestion, Question, Topic, VerificationRow } from "../types";
import { STATUS_META, VSTATUS, catLabel, fmtH, frac, pct, timeAgo } from "../util";
import { KpiStrip } from "./CommandCenter";
import { QCAudit } from "./QCAudit";

const THROTTLE_MS = 3000;

/** Analysis tab: what do investigators ask, which are gaps, who owns them, and are filled gaps correct? */
export function Analysis({ tick, evals, questions, qcTick, onToast }: { tick: number; evals: EvalSummary | null; questions: Question[]; qcTick: number; onToast: (m: string) => void }) {
  const [data, setData] = useState<AnalysisData | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const last = useRef(0);
  const timer = useRef<number>();

  // Fetch on open, then on relevant live events (throttled to one request / 3s).
  useEffect(() => {
    const load = () => {
      last.current = Date.now();
      backend.analysis().then((d) => { setData(d); setErr(null); }).catch((e) => setErr(String(e.message || e)));
    };
    const wait = THROTTLE_MS - (Date.now() - last.current);
    if (wait <= 0) load();
    else if (timer.current === undefined) {
      timer.current = window.setTimeout(() => { timer.current = undefined; load(); }, wait);
    }
  }, [tick]);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  if (!data) return <div className="page page-pad"><div className="empty">{err ? `Could not load analysis: ${err}` : "Loading analysis…"}</div></div>;
  const s = data.summary;
  const qc = data.qc;
  const sections: [string, string][] = [["topics", "Top topics"], ["gapqs", "Gap questions"], ["owners", "Owners & SLA"],
    ["verify", "Verification"], ["qc", "QC audit"], ["feedback", "Feedback"], ["evals", "Evals"]];
  return (
    <div className="page page-pad analysis">
      <header className="page-head">
        <div>
          <div className="micro eyebrow">For T&amp;S leaders</div>
          <h1>Analysis &amp; quality control</h1>
          <p className="muted">What investigators ask, which questions the SOPs can't answer, who owns each gap, and how we know the answers are right.</p>
        </div>
        <nav className="toc-inline" aria-label="Sections">{sections.map(([id, l]) => <a key={id} href={`#/analysis`} onClick={(e) => { e.preventDefault(); document.getElementById(`an-${id}`)?.scrollIntoView({ behavior: "smooth" }); }}>{l}</a>)}</nav>
      </header>
      <KpiStrip items={[
        { label: "Questions analysed", value: String(s.questions), sub: `${s.distinct_questions} distinct` },
        { label: "Gap questions", value: String(s.gap_questions), sub: "waiting on an owner" },
        { label: "Open gaps", value: String(s.open_gaps), sub: `${s.overdue_gaps} overdue`, tone: s.overdue_gaps ? "danger" : undefined },
        { label: "Avg time to answer", value: fmtH(s.avg_time_to_resolve_hours), sub: "owner SLA clock" },
        { label: "Filled gaps verified", value: s.filled ? pct(s.pct_verified) : "—", sub: `${s.verified}/${s.filled} passed all 6 checks` },
        { label: "QC accuracy", value: qc?.accuracy != null ? pct(qc.accuracy) : "—", sub: `${(qc?.correct ?? 0) + (qc?.incorrect ?? 0)} human audits`, tone: "signal" },
        { label: "Helpful rate", value: data.feedback.helpful + data.feedback.unhelpful ? pct(s.helpful_rate) : "—", sub: `${data.feedback.helpful + data.feedback.unhelpful} investigator votes` },
      ]} />

      <TopTopics data={data} />
      <GapQuestions rows={data.gap_questions} />
      <Owners data={data} />
      <VerificationSection rows={data.verification} />
      <Section id="qc" n={5} title="QC audit" caption="Automated QC checks every answer. About 20% of answered and needs-human questions are also sampled for a human QA review. An incorrect verdict counts against the cited SOP and, for SME-learned SOPs, feeds post-resolution monitoring.">
        <QCAudit tick={qcTick} onToast={onToast} />
      </Section>
      <Feedback data={data} />
      <Section id="evals" n={7} title="Evals" caption="Online evals on every answer. The offline golden set (python -m app.evals_runner) gates CI at 80%.">
        <EvalCharts evals={evals} questions={questions} />
      </Section>
    </div>
  );
}

function Section({ id, n, title, caption, children, right }: { id: string; n: number; title: string; caption: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="an-section" id={`an-${id}`}>
      <div className="an-head">
        <div>
          <h2><span className="an-num num">{String(n).padStart(2, "0")}</span>{title}</h2>
          <p className="an-caption">{caption}</p>
        </div>
        {right}
      </div>
      {children}
    </section>
  );
}

// 1 ------------------------------------------------------------------ topics
function TopTopics({ data }: { data: AnalysisData }) {
  const [mode, setMode] = useState<"topics" | "questions">("topics");
  const [openId, setOpenId] = useState<string | null>(null);
  const rows = data.top_topics;
  const max = Math.max(1, ...rows.map((t) => t.count), ...data.top_questions.map((t) => t.count));
  return (
    <Section id="topics" n={1} title="Top asked topics" caption="What investigators ask most, with similar questions grouped into topics. Striped bars are mostly unanswered: a knowledge gap."
      right={
        <div className="seg">
          <button className={mode === "topics" ? "active" : ""} onClick={() => setMode("topics")}>Topics</button>
          <button className={mode === "questions" ? "active" : ""} onClick={() => setMode("questions")}>Exact questions</button>
        </div>
      }>
      {mode === "topics" ? (
        rows.length === 0 ? <div className="empty">No questions yet.</div> : (
          <div className="topics">
            {rows.map((t, i) => <TopicRow key={t.id} t={t} rank={i + 1} max={max} open={openId === t.id} onToggle={() => setOpenId(openId === t.id ? null : t.id)} />)}
          </div>
        )
      ) : (
        <div className="topics">
          {data.top_questions.map((q, i) => (
            <div key={i} className={`topic ${q.gap_rate >= 0.5 ? "topic-gap" : ""}`}>
              <div className="topic-main">
                <span className="topic-rank">{i + 1}</span>
                <div className="topic-bar-wrap">
                  <div className="topic-line">
                    <span className="topic-label q">{q.text}</span>
                    {q.gap_rate >= 0.5 && <span className="gap-badge">GAP</span>}
                    <span className="topic-count">×{q.count}</span>
                  </div>
                  <div className="topic-track"><div className="topic-fill" style={{ width: `${(q.count / max) * 100}%` }} /></div>
                  <div className="topic-meta small muted">{catLabel(q.category)} · answered {pct(q.answered_rate)} · avg conf {pct(q.avg_confidence)}{q.top_sop ? ` · ${q.top_sop.id}` : ""} · last {timeAgo(q.last_asked)}</div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}

function TopicRow({ t, rank, max, open, onToggle }: { t: Topic; rank: number; max: number; open: boolean; onToggle: () => void }) {
  return (
    <div className={`topic ${t.is_gap ? "topic-gap" : ""}`}>
      <button className="topic-main" onClick={onToggle} aria-expanded={open}>
        <span className="topic-rank">{rank}</span>
        <div className="topic-bar-wrap">
          <div className="topic-line">
            <span className="topic-label">{t.label}</span>
            {t.is_gap && <span className="gap-badge">KNOWLEDGE GAP</span>}
            {!t.is_gap && t.gap_cluster_id && <span className="learned-badge">learned</span>}
            <span className={`chip cat-${t.category}`}>{catLabel(t.category)}</span>
            <span className="topic-count">×{t.count}</span>
          </div>
          <div className="topic-track">
            <div className="topic-fill fill-answered" style={{ width: `${(t.count / max) * t.answered_rate * 100}%` }} />
            <div className="topic-fill fill-gap" style={{ width: `${(t.count / max) * (1 - t.answered_rate) * 100}%` }} />
          </div>
          <div className="topic-meta small muted">
            answered <b>{pct(t.answered_rate)}</b> · avg confidence <b>{pct(t.avg_confidence)}</b>
            {t.top_sop ? <> · top SOP <span className="sop-id">{t.top_sop.id}</span> {t.top_sop.title}</> : " · no SOP cited"}
            {t.owner && <> · owner <b>{t.owner.name}</b> ({t.owner.team})</>}
            <span className="expand">{open ? <><ChevronUp size={12} aria-hidden /> hide</> : <><ChevronDown size={12} aria-hidden /> sample questions</>}</span>
          </div>
        </div>
      </button>
      {open && <ul className="topic-samples">{t.sample_questions.map((q, i) => <li key={i}>{q}</li>)}</ul>}
    </div>
  );
}

// 2 ------------------------------------------------------------ gap questions
function GapQuestions({ rows }: { rows: GapQuestion[] }) {
  const [status, setStatus] = useState<string>("all");
  const [owner, setOwner] = useState<string>("all");
  const owners = [...new Set(rows.map((r) => r.owner || "Unassigned"))];
  const shown = rows.filter((r) =>
    (status === "all" || (status === "overdue" ? r.overdue : r.status === status)) &&
    (owner === "all" || (r.owner || "Unassigned") === owner));
  return (
    <Section id="gapqs" n={2} title="Knowledge gap questions" caption="Every question the agents could not answer confidently, the gap cluster it joined, and the owner who must answer it.">
      <div className="chips-row">
        {[["all", "All"], ["gap", "Knowledge gap"], ["needs_human", "Needs human"], ["overdue", "Overdue"]].map(([k, l]) => (
          <button key={k} className={`fchip ${status === k ? "active" : ""}`} onClick={() => setStatus(k)}>{l}</button>
        ))}
        <span className="chips-sep" />
        <button className={`fchip ${owner === "all" ? "active" : ""}`} onClick={() => setOwner("all")}>All owners</button>
        {owners.map((o) => <button key={o} className={`fchip ${owner === o ? "active" : ""}`} onClick={() => setOwner(o)}>{o}</button>)}
      </div>
      {shown.length === 0 ? <div className="empty">No gap questions{rows.length ? " match these filters" : " right now: everything was answered"}.</div> : (
        <div className="table-wrap">
          <table className="an-table">
            <thead><tr><th>Question</th><th>Investigator</th><th>Case</th><th>Category</th><th>Conf.</th><th>Gap cluster</th><th>Owner</th><th>Status</th></tr></thead>
            <tbody>
              {shown.slice(0, 40).map((r) => (
                <tr key={r.id} className={r.overdue ? "row-overdue" : ""}>
                  <td className="td-q">{r.text}<div className="muted small">{r.id} · {timeAgo(r.created_at)}</div></td>
                  <td>{r.investigator}</td>
                  <td className="mono">{r.case_id}</td>
                  <td><span className={`chip cat-${r.category}`}>{catLabel(r.category)}</span></td>
                  <td>{pct(r.confidence ?? undefined)}</td>
                  <td>{r.cluster_id ? <><span className="mono">{r.cluster_id}</span><div className="small muted">{r.cluster_label}</div></> : "—"}</td>
                  <td>{r.owner ? <><b>{r.owner}</b><div className="small muted">{r.owner_team}</div></> : "—"}</td>
                  <td>
                    <span className={`status ${STATUS_META[r.status]?.cls || ""}`}>{STATUS_META[r.status]?.label || r.status}</span>
                    {r.cluster_status && <div className="small muted">cluster {r.cluster_status.replace("_", " ")}</div>}
                    {r.overdue && <div className="small sla-overdue-text">SLA overdue</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length > 40 && <div className="muted small">Showing 40 of {shown.length}.</div>}
        </div>
      )}
    </Section>
  );
}

// 3 ------------------------------------------------------------------ owners
function Owners({ data }: { data: AnalysisData }) {
  return (
    <Section id="owners" n={3} title="Gap ownership & SLA" caption="Each gap is routed to a policy owner (keyword rules first, then the category default). Red means past SLA. Time runs on the demo clock: 1 real minute = 1 SLA hour.">
      {data.owners.length === 0 ? <div className="empty">No gaps assigned yet.</div> : (
        <div className="owner-grid">
          {data.owners.map((o) => (
            <div key={o.name} className={`owner-card ${o.overdue ? "owner-overdue" : ""}`}>
              <div className="owner-top">
                <div>
                  <div className="owner-name">{o.name}</div>
                  <div className="muted small">{o.team} · backup {o.backup} · SLA {o.sla_hours}h</div>
                </div>
                {o.overdue > 0 && <span className="overdue-pill">{o.overdue} OVERDUE</span>}
              </div>
              <div className="owner-counts">
                <Count n={o.open + o.escalated} label="to answer" cls={o.open + o.escalated ? "c-warn" : ""} />
                <Count n={o.reopened} label="reopened" cls={o.reopened ? "c-bad" : ""} />
                <Count n={o.pending_review} label="in peer review" cls={o.pending_review ? "c-proc" : ""} />
                <Count n={o.resolved} label="verified" cls={o.resolved ? "c-good" : ""} />
              </div>
              <div className="owner-foot small">
                <span>avg time to answer <b>{fmtH(o.avg_time_to_resolve_hours)}</b></span>
                <span>on time <b>{o.on_time_rate == null ? "—" : pct(o.on_time_rate)}</b></span>
                <span>waiting Qs <b>{o.waiting_questions}</b></span>
                <span>hours saved <b>{Math.round(o.est_hours_saved)}h</b></span>
              </div>
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}

const Count = ({ n, label, cls }: { n: number; label: string; cls: string }) => (
  <div className={`owner-count ${cls}`}><b>{n}</b><span>{label}</span></div>
);

// 4 ------------------------------------------------------------ verification
const CHECK_EXPLAINERS: [LucideIcon, string, string][] = [
  [ShieldCheck, "Guardrail scan", "SME text has no PII, no prompt-injection text and no blanket or discriminatory enforcement. Injection = article quarantined."],
  [Scale, "Policy conflict check", "Compared with the closest existing SOPs. Recommending a much harsher action (e.g. ban on a first offense where the SOP says warn) fails."],
  [RefreshCw, "Re-answer test", "The questions that were waiting are re-run: are they now answered, citing the new article, with higher confidence?"],
  [FlaskConical, "Held-out paraphrase probes", "3 reworded questions run with the original questions held out; ≥2 must be answered from the SME text alone."],
  [UsersRound, "Two-person peer review", "The article is provisional (answers are labelled) until a second person, not the resolver, approves it."],
  [ChartLine, "Monitoring + feedback", "Later matching questions, thumbs votes and QC audits are tracked; 2 new gaps, or 2+ unhelpful votes that are ≥40% of votes, automatically reopen the gap."],
];

function VerificationSection({ rows }: { rows: VerificationRow[] }) {
  return (
    <Section id="verify" n={4} title="How we know a filled gap is correct" caption="An SME answer is never trusted blindly: the Verifier agent runs 5 automated checks, a peer runs the 6th, and monitoring keeps checking after go-live.">
      <div className="explain-grid">
        {CHECK_EXPLAINERS.map(([Icon, name, text], i) => (
          <div key={name} className="explain">
            <div className="explain-top"><span className="explain-icon" aria-hidden><Icon size={14} /></span><b>{i + 1}. {name}</b></div>
            <div className="small muted">{text}</div>
          </div>
        ))}
      </div>
      {rows.length === 0 ? (
        <div className="empty">No gaps filled yet. Resolve an escalated gap on the Gaps page to see its verification card here.</div>
      ) : (
        <div className="vcards">
          {rows.map((v) => {
            const meta = VSTATUS[v.status];
            return (
              <div key={v.cluster_id} className="vcard">
                <div className="vcard-top">
                  <span className={`vbadge ${meta.cls}`}><meta.icon size={12} aria-hidden /> {meta.label}</span>
                  <span className="vscore">{Math.round(v.score * 100)}%<span className="muted small"> · {v.checks.filter((c) => c.passed).length}/6 checks</span></span>
                </div>
                <div className="vtitle">{v.label} <span className="muted small">{v.cluster_id} → <span className="sop-id">{v.article_id}</span></span></div>
                <div className="vwho small">
                  <span>Owner <b>{v.owner || "—"}</b>{v.owner_team ? ` (${v.owner_team})` : ""}</span>
                  <span>resolved by <b>{v.resolved_by || "—"}</b> → reviewer <b>{v.reviewer || "pending"}</b></span>
                  {v.time_to_resolve_hours != null && <span>answered in <b>{fmtH(v.time_to_resolve_hours)}</b></span>}
                </div>
                <ul className="checklist">
                  {v.checks.map((c) => (
                    <li key={c.name} className={`ck ck-${c.state}`}>
                      <span className="ck-icon" aria-hidden>{c.state === "pass" ? <CircleCheck size={13} /> : c.state === "fail" ? <CircleX size={13} /> : <CircleEllipsis size={13} />}</span>
                      <div><b>{c.name}</b><div className="small ck-detail">{c.detail}</div></div>
                    </li>
                  ))}
                </ul>
                {v.probes.length > 0 && (
                  <details className="probes small">
                    <summary>Paraphrase probes used</summary>
                    <ul>{v.probes.map((p, i) => <li key={i} className={p.answered && p.cites_article ? "ok" : "bad"}>{p.answered && p.cites_article ? <CircleCheck size={12} aria-hidden /> : <CircleX size={12} aria-hidden />} {p.text} <span className="muted">({pct(p.confidence)})</span></li>)}</ul>
                  </details>
                )}
              </div>
            );
          })}
        </div>
      )}
    </Section>
  );
}

// 5 ---------------------------------------------------------------- feedback
function Feedback({ data }: { data: AnalysisData }) {
  const f = data.feedback;
  const cats = Object.entries(f.by_category).sort((a, b) => (b[1].helpful + b[1].unhelpful) - (a[1].helpful + a[1].unhelpful));
  return (
    <Section id="feedback" n={6} title="Investigator feedback" caption="Thumbs up / down from investigators on the answers they received: the ground truth our automated evals approximate.">
      {f.helpful + f.unhelpful === 0 ? <div className="empty">No feedback yet. Investigators rate answers with the thumbs buttons under each Action Verdict.</div> : (
        <div className="fb-wrap">
          <div className="fb-big">
            <div className="fb-rate num">{pct(f.helpful_rate)}</div>
            <div className="muted small">helpful · <ThumbsUp size={12} aria-hidden /> {f.helpful} / <ThumbsDown size={12} aria-hidden /> {f.unhelpful} on {f.rated_questions} answers</div>
          </div>
          <div className="fb-bars">
            {cats.map(([k, c]) => (
              <div key={k} className="bar-row">
                <span className="bar-label">{catLabel(k)}</span>
                <div className="bar-track"><div className={`bar-fill ${c.helpful_rate >= 0.8 ? "fill-good" : "fill-warn"}`} style={{ width: `${c.helpful_rate * 100}%` }} /></div>
                <span className="bar-val">{pct(c.helpful_rate)} <span className="muted">({c.helpful + c.unhelpful})</span></span>
              </div>
            ))}
          </div>
        </div>
      )}
    </Section>
  );
}

export function EvalCharts({ evals, questions }: { evals: EvalSummary | null; questions: Question[] }) {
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
