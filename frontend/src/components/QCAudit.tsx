import { useEffect, useRef, useState } from "react";
import { Check, X } from "lucide-react";
import { backend } from "../api";
import type { QCSummary } from "../types";
import { pct, timeAgo } from "../util";
import { QCStamp, VERDICT_META, VerdictTag } from "./Verdict";

/** Human QC audit: sampled answers, reviewer verdicts, accuracy overall and by verdict. */
export function QCAudit({ tick, onToast }: { tick: number; onToast: (m: string) => void }) {
  const [data, setData] = useState<QCSummary | null>(null);
  const [reviewer, setReviewer] = useState("QA · You");
  const [busy, setBusy] = useState<string | null>(null);
  const last = useRef(0);
  const timer = useRef<number>();

  const load = () => { last.current = Date.now(); backend.qc().then(setData).catch(() => undefined); };
  useEffect(() => {
    const wait = 2000 - (Date.now() - last.current);
    if (wait <= 0) load();
    else if (timer.current === undefined) timer.current = window.setTimeout(() => { timer.current = undefined; load(); }, wait);
  }, [tick]);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const review = async (id: string, verdict: "correct" | "incorrect") => {
    if (!reviewer.trim()) { onToast("Enter a reviewer name first"); return; }
    setBusy(id);
    try {
      await backend.qcReview(id, { verdict, reviewer: reviewer.trim() });
      onToast(verdict === "correct" ? `${id} marked correct` : `${id} marked incorrect: counted against the cited SOP`);
      load();
    } catch (e) { onToast(`QC review failed: ${(e as Error).message}`); }
    finally { setBusy(null); }
  };

  if (!data) return <div className="empty">Loading QC audit…</div>;
  const reviewedN = data.correct + data.incorrect;
  const verdicts = Object.entries(data.by_verdict).sort((a, b) => (b[1].correct + b[1].incorrect) - (a[1].correct + a[1].incorrect));
  return (
    <div className="qc">
      <dl className="kpis kpis-inline">
        <div className="kpi"><dt className="micro">Sample rate</dt><dd className="kpi-v num">{pct(data.sample_rate)}</dd><dd className="kpi-sub">{data.sampled} of {data.eligible} eligible</dd></div>
        <div className="kpi kpi-signal"><dt className="micro">QC accuracy</dt><dd className="kpi-v num">{data.accuracy == null ? "—" : pct(data.accuracy)}</dd><dd className="kpi-sub">{data.correct} correct / {data.incorrect} incorrect</dd></div>
        <div className="kpi"><dt className="micro">Awaiting review</dt><dd className="kpi-v num">{data.pending}</dd><dd className="kpi-sub">in the QC queue</dd></div>
        <div className="kpi"><dt className="micro">Auto-QC flagged</dt><dd className="kpi-v num">{data.auto_flagged}</dd><dd className="kpi-sub">of {data.auto_checked} answers checked</dd></div>
      </dl>

      {verdicts.length > 0 && (
        <div className="qc-byverdict">
          <h3 className="micro sub-h">Accuracy by verdict</h3>
          {verdicts.map(([v, b]) => {
            const m = VERDICT_META[v as keyof typeof VERDICT_META];
            return (
              <div key={v} className="bar-row">
                <span className={`bar-label tone-${m?.tone || "hold"}`}>{m?.label || v}</span>
                <div className="bar-track"><div className={`bar-fill ${b.accuracy >= 0.85 ? "fill-ok" : "fill-warn"}`} style={{ width: `${b.accuracy * 100}%` }} /></div>
                <span className="bar-val num">{pct(b.accuracy)} <span className="muted">({b.correct + b.incorrect})</span></span>
              </div>
            );
          })}
        </div>
      )}

      <div className="qc-head">
        <h3 className="micro sub-h">QC queue</h3>
        <label className="reviewer"><span className="micro">Reviewer</span>
          <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} aria-label="Reviewer name" />
        </label>
      </div>
      {(data.queue || []).length === 0 ? <div className="empty">Queue is empty. New answered questions are sampled as they arrive.</div> : (
        <div className="table-wrap">
          <table className="an-table">
            <thead><tr><th>Question</th><th>Action verdict</th><th>Auto QC</th><th>Conf.</th><th className="ta-r">Human verdict</th></tr></thead>
            <tbody>
              {(data.queue || []).slice(0, 12).map((r) => (
                <tr key={r.id}>
                  <td className="td-q">{r.text}<div className="muted small"><span className="mono">{r.id}</span> · {r.investigator} · sampled {timeAgo(r.sampled_at)}</div></td>
                  <td><VerdictTag plan={r.action_plan} size="xs" />{r.citations[0] && <div className="small muted mono">{r.citations.map((c) => c.id).join(", ")}</div>}</td>
                  <td><QCStamp qc={r.qc} compact /></td>
                  <td className="num">{pct(r.confidence ?? undefined)}</td>
                  <td className="ta-r nowrap">
                    <button className="btn btn-sm btn-ghost" disabled={busy === r.id} onClick={() => void review(r.id, "correct")} aria-label={`Mark ${r.id} correct`}><Check size={13} aria-hidden /> Correct</button>{" "}
                    <button className="btn btn-sm btn-ghost btn-ghost-danger" disabled={busy === r.id} onClick={() => void review(r.id, "incorrect")} aria-label={`Mark ${r.id} incorrect`}><X size={13} aria-hidden /> Incorrect</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h3 className="micro sub-h">Reviewed <span className="muted num">{reviewedN}</span></h3>
      {(data.reviewed || []).length === 0 ? <div className="empty small">No reviews yet.</div> : (
        <ul className="qc-reviewed">
          {(data.reviewed || []).slice(0, 10).map((r) => (
            <li key={r.id + (r.reviewed_at || "")}>
              <span className={`qcv ${r.verdict === "correct" ? "tone-ok" : "tone-danger"}`}>{r.verdict === "correct" ? <Check size={12} aria-hidden /> : <X size={12} aria-hidden />}{r.verdict?.toUpperCase()}</span>
              <span className="mono muted">{r.id}</span>
              <span className="qc-r-text">{r.text}</span>
              <VerdictTag plan={r.action_plan} size="xs" />
              <span className="muted small nowrap">{r.reviewer} · {timeAgo(r.reviewed_at || r.sampled_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
