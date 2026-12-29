import { Fragment, useMemo, useState } from "react";
import { Search } from "lucide-react";
import type { KBArticle } from "../types";
import { catLabel, timeAgo } from "../util";

export function Knowledge({ kb, highlight }: { kb: KBArticle[]; highlight: string | null }) {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<"all" | "seed" | "sme_learned">("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return [...kb]
      .filter((a) => filter === "all" || a.source === filter)
      .filter((a) => !needle || `${a.id} ${a.title} ${a.body}`.toLowerCase().includes(needle))
      .sort((a, b) => (a.source === b.source ? a.id.localeCompare(b.id) : a.source === "sme_learned" ? -1 : 1));
  }, [kb, q, filter]);
  const learned = kb.filter((a) => a.source === "sme_learned" && a.status !== "rejected").length;
  return (
    <div className="page page-pad">
      <header className="page-head">
        <div>
          <div className="micro eyebrow">Retrieval corpus</div>
          <h1>Knowledge base</h1>
          <p className="muted"><span className="num">{kb.length}</span> SOP articles · <span className="num">{learned}</span> learned from SME answers. Rejected and quarantined articles are kept out of retrieval.</p>
        </div>
        <div className="kb-tools">
          <div className="seg">
            {([["all", "All"], ["seed", "Seed SOPs"], ["sme_learned", "SME learned"]] as const).map(([k, l]) => (
              <button key={k} className={filter === k ? "active" : ""} onClick={() => setFilter(k)}>{l}</button>
            ))}
          </div>
          <label className="search"><Search size={14} aria-hidden /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search SOPs" aria-label="Search SOPs" /></label>
        </div>
      </header>
      {kb.length === 0 ? <div className="empty">Knowledge base not loaded yet.</div> : (
        <div className="table-wrap">
          <table className="an-table kb-table">
            <thead><tr><th>SOP</th><th>Title</th><th>Category</th><th>Source</th><th>Status</th><th>Owner</th><th className="ta-r">QC incorrect</th></tr></thead>
            <tbody>
              {rows.map((a) => (
                <Fragment key={a.id}>
                  <tr className={`kb-row ${a.id === highlight ? "flash" : ""} ${a.status === "rejected" ? "row-muted" : ""}`}
                    onClick={() => setOpenId(openId === a.id ? null : a.id)} tabIndex={0}
                    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpenId(openId === a.id ? null : a.id); } }}
                    aria-expanded={openId === a.id}>
                    <td><span className="sop-pill">{a.id}</span></td>
                    <td className="td-q">{a.title}{a.source === "sme_learned" && <div className="muted small">{timeAgo(a.created_at)}</div>}</td>
                    <td>{catLabel(a.category)}</td>
                    <td><span className={`src ${a.source === "sme_learned" ? "src-learned" : ""}`}>{a.source === "sme_learned" ? "SME learned" : "Seed"}</span></td>
                    <td><span className={`src kbs-${a.status || "verified"}`}>{a.status || "verified"}{a.quarantined ? " · quarantined" : ""}</span></td>
                    <td className="small">{a.owner || "—"}</td>
                    <td className={`ta-r num ${a.qc_incorrect ? "danger-text" : "muted"}`}>{a.qc_incorrect || 0}</td>
                  </tr>
                  {openId === a.id && (
                    <tr className="kb-body-row"><td colSpan={7}><p className="kb-body">{a.body}</p></td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
