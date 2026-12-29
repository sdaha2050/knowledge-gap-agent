import type { EvalSummary, GapCluster, Question } from "../types";
import { pct } from "../util";
import { Feed } from "./Feed";
import { GapsCompact } from "./Gaps";
import { Trace } from "./Trace";

type Props = {
  evals: EvalSummary | null; gaps: GapCluster[]; questions: Question[]; selected: Question | null; following: boolean;
  hlGap: string | null; disabled: boolean;
  onSelect: (id: string) => void; onFollow: () => void; onOpenCopilot: () => void; onOpenGaps: () => void;
  onFeedback: (id: string, helpful: boolean) => Promise<void>;
};

export function KpiStrip({ items }: { items: { label: string; value: string; sub?: string; tone?: string }[] }) {
  return (
    <dl className="kpis">
      {items.map((k) => (
        <div key={k.label} className={`kpi ${k.tone ? `kpi-${k.tone}` : ""}`}>
          <dt className="micro">{k.label}</dt>
          <dd className="kpi-v num">{k.value}</dd>
          {k.sub && <dd className="kpi-sub">{k.sub}</dd>}
        </div>
      ))}
    </dl>
  );
}

export function CommandCenter(p: Props) {
  const e = p.evals;
  const open = p.gaps.filter((g) => ["open", "escalated", "reopened"].includes(g.status)).length;
  const overdue = p.gaps.filter((g) => g.overdue).length;
  const verified = p.gaps.filter((g) => g.status === "resolved").length;
  return (
    <div className="page page-command">
      <section className="hero" aria-labelledby="hero-h">
        <picture className="hero-media" aria-hidden>
          <source srcSet="/img/hero-constellation.webp" type="image/webp" />
          <img src="/img/hero-constellation.png" alt="" />
        </picture>
        <div className="hero-fade" aria-hidden />
        <div className="hero-copy">
          <div className="micro eyebrow"><span className="live-dot" aria-hidden /> Trust &amp; Safety command center</div>
          <h1 id="hero-h">Every case question gets an action.<br />Every unanswered one gets an owner.</h1>
          <p className="hero-sub">Nine agents answer from your SOPs, tell investigators exactly what to do next, and route anything the SOPs don't cover to the person who owns it, with an SLA.</p>
        </div>
        <KpiStrip items={[
          { label: "Questions handled", value: String(e?.total ?? 0) },
          { label: "Auto-answered", value: pct(e?.answered_rate), tone: "signal" },
          { label: "Avg confidence", value: pct(e?.avg_confidence) },
          { label: "Groundedness", value: pct(e?.avg_groundedness) },
          { label: "Guardrail blocks", value: pct(e?.guardrail_block_rate) },
          { label: "Open gaps", value: String(open), sub: overdue ? `${overdue} overdue` : `${verified} verified`, tone: overdue ? "danger" : undefined },
          { label: "SIM hours saved", value: `${Math.round(e?.hours_saved ?? 0)}h`, tone: "signal" },
        ]} />
      </section>
      <main className="workspace">
        <Feed questions={p.questions} selectedId={p.selected?.id ?? null} following={p.following} onSelect={p.onSelect}
          onFollow={p.onFollow} onOpenCopilot={p.onOpenCopilot} disabled={p.disabled} />
        <Trace q={p.selected} following={p.following} onFeedback={p.onFeedback} />
        <GapsCompact gaps={p.gaps} highlightId={p.hlGap} onOpenBoard={p.onOpenGaps} />
      </main>
    </div>
  );
}
