import { useState } from "react";
import type { GapCluster, GapStatus } from "../types";
import { VSTATUS, catLabel, exampleAnswer, RISKY_ANSWER, slaText, timeAgo } from "../util";

type Props = {
  gaps: GapCluster[];
  highlightId: string | null;
  onResolve: (id: string, answer: string, title?: string, resolvedBy?: string) => Promise<void>;
  onReview: (id: string, reviewer: string, approve: boolean, note?: string) => Promise<void>;
};

const ORDER: Record<GapStatus, number> = { reopened: 0, escalated: 1, pending_review: 2, open: 3, resolved: 4 };
const STATUS_LABEL: Record<GapStatus, string> = {
  open: "OPEN", escalated: "ESCALATED", pending_review: "PEER REVIEW", resolved: "RESOLVED", reopened: "REOPENED",
};

export function Gaps({ gaps, highlightId, onResolve, onReview }: Props) {
  const sorted = [...gaps].sort((a, b) => (ORDER[a.status] ?? 9) - (ORDER[b.status] ?? 9) || b.count - a.count);
  return (
    <section className="panel gaps">
      <div className="panel-head">
        <h2><span className="step-num">3</span> Knowledge Gaps</h2>
        <span className="muted small">escalate at 3 similar · owner + SLA</span>
      </div>
      <div className="gaps-list">
        {sorted.length === 0 && <div className="empty">No gaps yet. Questions the KB can’t answer confidently will cluster here.</div>}
        {sorted.map((g) => <GapCard key={g.id} g={g} highlight={g.id === highlightId} onResolve={onResolve} onReview={onReview} />)}
      </div>
    </section>
  );
}

function GapCard({ g, highlight, onResolve, onReview }: { g: GapCluster; highlight: boolean } & Pick<Props, "onResolve" | "onReview">) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState(g.proposed_sop?.title || g.label);
  const [body, setBody] = useState(g.proposed_sop?.body || "");
  const [who, setWho] = useState(g.owner?.name || "");
  const [reviewer, setReviewer] = useState(g.owner?.backup || "");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const progress = Math.min(1, g.count / 3);
  const canResolve = g.status === "escalated" || g.status === "reopened";
  const sla = slaText(g);
  const v = g.verification;
  const vs = v ? VSTATUS[v.status] : null;

  const start = () => {
    setTitle((g.proposed_sop?.title || g.label).replace(/^Proposed SOP: /, ""));
    setBody(exampleAnswer(g) || g.proposed_sop?.body || "");
    setWho(g.owner?.name || "");
    setErr(null);
    setOpen(true);
  };
  const submit = async () => {
    if (!body.trim()) return;
    setSaving(true); setErr(null);
    try { await onResolve(g.id, body, title || undefined, who.trim() || undefined); setOpen(false); setReviewer(g.owner?.backup || ""); }
    catch (e) { setErr(String((e as Error).message || e)); }
    finally { setSaving(false); }
  };
  const review = async (approve: boolean) => {
    if (!reviewer.trim()) { setErr("Enter the reviewer's name"); return; }
    setSaving(true); setErr(null);
    try { await onReview(g.id, reviewer.trim(), approve, note.trim() || undefined); setNote(""); }
    catch (e) { setErr(String((e as Error).message || e)); }
    finally { setSaving(false); }
  };

  return (
    <div className={`gcard g-${g.status} ${highlight ? "flash" : ""}`}>
      <div className="gcard-top">
        <span className={`gstatus gs-${g.status}`}>{STATUS_LABEL[g.status] || g.status}</span>
        {vs && <span className={`vbadge ${vs.cls}`} title="How we know the filled gap is correct">{vs.icon} {vs.label} · {Math.round((v!.score || 0) * 100)}%</span>}
        <span className="gcount" title="similar questions">×{g.count}</span>
      </div>
      <div className="glabel">{g.label}</div>
      <div className="muted small">{catLabel(g.category)} · last {timeAgo(g.last_seen)} · ~{Math.round(g.est_hours_saved)}h SIM time</div>
      {g.owner && (
        <div className="gowner small">
          <span className="owner-avatar" aria-hidden>{initials(g.owner.name)}</span>
          <span title={g.owner.routed_by ? `Routed by ${g.owner.routed_by}` : undefined}>
            <b>{g.owner.name}</b> <span className="muted">· {g.owner.team}</span>
          </span>
          {sla && <span className={`sla ${sla.cls}`} title={`SLA ${g.owner.sla_hours}h (demo clock)`}>{sla.text}</span>}
        </div>
      )}
      {g.status === "open" && (
        <div className="gprogress" title="Escalates to SME at 3 similar questions">
          <div style={{ width: `${progress * 100}%` }} />
        </div>
      )}
      <ul className="gsamples">
        {g.sample_questions.slice(0, 3).map((s, i) => <li key={i}>{s}</li>)}
      </ul>

      {g.status === "reopened" && v && !open && (
        <div className="reopen-note small">↺ Reopened{v.status === "failed" ? " by peer reviewer" : " by post-resolution monitoring"} — back with {g.owner?.name || "the owner"} (fresh SLA).</div>
      )}

      {canResolve && g.proposed_sop && !open && (
        <div className="proposal">
          <div className="proposal-head">Curator’s proposed SOP</div>
          <div className="proposal-title">{g.proposed_sop.title}</div>
          <pre className="proposal-body">{g.proposed_sop.body}</pre>
          <button className="btn btn-primary btn-sm" onClick={start}>Resolve as owner</button>
        </div>
      )}
      {canResolve && !g.proposed_sop && !open && (
        <button className="btn btn-primary btn-sm" onClick={start}>Resolve as owner</button>
      )}
      {open && (
        <div className="resolve">
          <label className="small muted">SOP title</label>
          <input value={title} onChange={(e) => setTitle(e.target.value)} />
          <div className="resolve-label-row">
            <label className="small muted">SME answer (goes live as a provisional KB article)</label>
            <span className="small">
              <button className="link" type="button" onClick={() => setBody(exampleAnswer(g) || "")}>example answer</button>
              {" · "}
              <button className="link link-bad" type="button" onClick={() => setBody(RISKY_ANSWER)} title="Demo: the policy conflict check should flag this">risky answer</button>
            </span>
          </div>
          <textarea rows={6} value={body} onChange={(e) => setBody(e.target.value)} />
          <label className="small muted">Resolved by</label>
          <input value={who} onChange={(e) => setWho(e.target.value)} placeholder="Owner name" />
          {err && <div className="error small">{err}</div>}
          <div className="resolve-actions">
            <button className="btn btn-ghost btn-sm" onClick={() => setOpen(false)} disabled={saving}>Cancel</button>
            <button className="btn btn-primary btn-sm" onClick={() => void submit()} disabled={saving || !body.trim()}>
              {saving ? "Teaching + verifying…" : "Publish & verify"}
            </button>
          </div>
        </div>
      )}

      {v && (g.status === "pending_review" || g.status === "resolved" || g.status === "reopened") && <MiniChecks g={g} />}

      {g.status === "pending_review" && (
        <div className="review">
          <div className="review-head small">Two-person rule — a second person must approve <span className="muted">(resolved by {g.resolved_by})</span></div>
          <div className="review-row">
            <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Reviewer name" aria-label="Reviewer name" />
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" aria-label="Review note" />
          </div>
          {err && <div className="error small">{err}</div>}
          <div className="resolve-actions">
            <button className="btn btn-stop btn-sm" onClick={() => void review(false)} disabled={saving}>Reject</button>
            <button className="btn btn-start btn-sm" onClick={() => void review(true)} disabled={saving}>Approve as peer reviewer</button>
          </div>
        </div>
      )}
      {g.status === "resolved" && (
        <div className="resolved-note">✓ Verified into KB{v?.verified_by ? ` (approved by ${v.verified_by})` : ""} — future questions like this are auto-answered.</div>
      )}
    </div>
  );
}

function MiniChecks({ g }: { g: GapCluster }) {
  const v = g.verification!;
  return (
    <ul className="minichecks">
      {v.checks.map((c) => (
        <li key={c.name} className={`mc mc-${c.state}`} title={c.detail}>
          <span className="mc-icon">{c.state === "pass" ? "✓" : c.state === "fail" ? "✗" : "…"}</span>{c.name}
        </li>
      ))}
    </ul>
  );
}

const initials = (n: string) => n.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
