import { useState } from "react";
import type { GapCluster } from "../types";
import { catLabel, timeAgo } from "../util";

type Props = {
  gaps: GapCluster[];
  highlightId: string | null;
  onResolve: (id: string, answer: string, title?: string) => Promise<void>;
};

const ORDER: Record<GapCluster["status"], number> = { escalated: 0, open: 1, resolved: 2 };

export function Gaps({ gaps, highlightId, onResolve }: Props) {
  const sorted = [...gaps].sort((a, b) => ORDER[a.status] - ORDER[b.status] || b.count - a.count);
  return (
    <section className="panel gaps">
      <div className="panel-head">
        <h2><span className="step-num">3</span> Knowledge Gaps</h2>
        <span className="muted small">escalate at 3 similar</span>
      </div>
      <div className="gaps-list">
        {sorted.length === 0 && <div className="empty">No gaps yet. Questions the KB can’t answer confidently will cluster here.</div>}
        {sorted.map((g) => <GapCard key={g.id} g={g} highlight={g.id === highlightId} onResolve={onResolve} />)}
      </div>
    </section>
  );
}

function GapCard({ g, highlight, onResolve }: { g: GapCluster; highlight: boolean; onResolve: Props["onResolve"] }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState(g.proposed_sop?.title || g.label);
  const [body, setBody] = useState(g.proposed_sop?.body || "");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const progress = Math.min(1, g.count / 3);

  const start = () => {
    setTitle(g.proposed_sop?.title || g.label);
    setBody(g.proposed_sop?.body || "");
    setOpen(true);
  };
  const submit = async () => {
    if (!body.trim()) return;
    setSaving(true); setErr(null);
    try { await onResolve(g.id, body, title || undefined); setOpen(false); }
    catch (e) { setErr(String((e as Error).message || e)); }
    finally { setSaving(false); }
  };

  return (
    <div className={`gcard g-${g.status} ${highlight ? "flash" : ""}`}>
      <div className="gcard-top">
        <span className={`gstatus gs-${g.status}`}>{g.status.toUpperCase()}</span>
        <span className="gcount" title="similar questions">×{g.count}</span>
      </div>
      <div className="glabel">{g.label}</div>
      <div className="muted small">{catLabel(g.category)} · last {timeAgo(g.last_seen)} · ~{Math.round(g.est_hours_saved)}h SIM time</div>
      {g.status === "open" && (
        <div className="gprogress" title="Escalates to SME at 3 similar questions">
          <div style={{ width: `${progress * 100}%` }} />
        </div>
      )}
      <ul className="gsamples">
        {g.sample_questions.slice(0, 3).map((s, i) => <li key={i}>{s}</li>)}
      </ul>

      {g.status === "escalated" && g.proposed_sop && !open && (
        <div className="proposal">
          <div className="proposal-head">Curator’s proposed SOP</div>
          <div className="proposal-title">{g.proposed_sop.title}</div>
          <pre className="proposal-body">{g.proposed_sop.body}</pre>
          <button className="btn btn-primary btn-sm" onClick={start}>Resolve as SME</button>
        </div>
      )}
      {g.status === "escalated" && !g.proposed_sop && !open && (
        <button className="btn btn-primary btn-sm" onClick={start}>Resolve as SME</button>
      )}
      {open && (
        <div className="resolve">
          <label className="small muted">SOP title</label>
          <input value={title} onChange={(e) => setTitle(e.target.value)} />
          <label className="small muted">SME answer (becomes a new KB article)</label>
          <textarea rows={7} value={body} onChange={(e) => setBody(e.target.value)} />
          {err && <div className="error small">{err}</div>}
          <div className="resolve-actions">
            <button className="btn btn-ghost btn-sm" onClick={() => setOpen(false)} disabled={saving}>Cancel</button>
            <button className="btn btn-primary btn-sm" onClick={() => void submit()} disabled={saving || !body.trim()}>
              {saving ? "Teaching the KB…" : "Publish & learn"}
            </button>
          </div>
        </div>
      )}
      {g.status === "resolved" && (
        <div className="resolved-note">✓ Learned into KB — future questions like this are auto-answered.</div>
      )}
    </div>
  );
}
