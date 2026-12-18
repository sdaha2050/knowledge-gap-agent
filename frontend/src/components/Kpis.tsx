import type { EvalSummary, GapCluster } from "../types";
import { pct } from "../util";

export function Kpis({ evals, gaps }: { evals: EvalSummary | null; gaps: GapCluster[] }) {
  const e = evals;
  const blocks = e ? Math.round((e.guardrail_block_rate > 1 ? e.guardrail_block_rate / 100 : e.guardrail_block_rate) * e.total) : 0;
  const openGaps = gaps.filter((g) => g.status !== "resolved").length;
  const escalated = gaps.filter((g) => g.status === "escalated").length;
  const items: { label: string; value: string; sub?: string; tone?: string }[] = [
    { label: "Questions handled", value: e ? String(e.total) : "—", sub: "live from investigators" },
    { label: "Auto-answered", value: e ? pct(e.answered_rate) : "—", sub: "no SIM ticket needed", tone: "good" },
    { label: "Avg confidence", value: e ? pct(e.avg_confidence) : "—", sub: "Drafter self-score" },
    { label: "Groundedness", value: e ? pct(e.avg_groundedness) : "—", sub: "answer backed by SOPs", tone: "good" },
    { label: "Guardrail blocks", value: e ? String(blocks) : "—", sub: e ? `${pct(e.guardrail_block_rate, 1)} · ${pct(e.needs_human_rate)} to human` : "", tone: "bad" },
    { label: "Knowledge gaps", value: String(openGaps), sub: `${escalated} escalated to SMEs${e ? ` · ${pct(e.gap_rate)} rate` : ""}`, tone: "gap" },
    { label: "Est. hours saved", value: e ? `${Math.round(e.hours_saved)}h` : "—", sub: "vs ~4h SIM wait each", tone: "good" },
  ];
  return (
    <section className="kpis">
      {items.map((k) => (
        <div key={k.label} className={`kpi ${k.tone ? `kpi-${k.tone}` : ""}`}>
          <div className="kpi-label">{k.label}</div>
          <div className="kpi-value">{k.value}</div>
          <div className="kpi-sub">{k.sub}</div>
        </div>
      ))}
    </section>
  );
}
