import { CornerDownLeft, MessageSquareText, Radio } from "lucide-react";
import type { Question } from "../types";
import { STATUS_META, catLabel, frac, timeAgo } from "../util";
import { QCStamp, VerdictTag } from "./Verdict";

type Props = {
  questions: Question[];
  selectedId: string | null;
  following: boolean;
  onSelect: (id: string) => void;
  onFollow: () => void;
  onOpenCopilot: () => void;
  disabled: boolean;
};

export function Feed({ questions, selectedId, following, onSelect, onFollow, onOpenCopilot, disabled }: Props) {
  return (
    <section className="panel" aria-labelledby="feed-h">
      <div className="panel-head">
        <h2 id="feed-h" className="micro">Live questions</h2>
        <span className="micro muted num">{questions.length}</span>
        <span className="grow" />
        {!following && (
          <button className="link-btn" onClick={onFollow}><Radio size={12} aria-hidden /> Follow live</button>
        )}
      </div>
      <button className="ask-entry" onClick={onOpenCopilot} disabled={disabled}>
        <MessageSquareText size={15} aria-hidden />
        <span>Ask Copilot a case question</span>
        <CornerDownLeft size={13} aria-hidden className="muted" />
      </button>
      <div className="panel-body list">
        {questions.length === 0 && <div className="empty">{disabled ? "Connecting to the agent backend…" : "Waiting for the first investigator question…"}</div>}
        {questions.map((q) => {
          const m = STATUS_META[q.status] || STATUS_META.processing;
          const c = frac(q.confidence);
          return (
            <button key={q.id} className={`qrow ${q.id === selectedId ? "selected" : ""}`} onClick={() => onSelect(q.id)}
              aria-current={q.id === selectedId ? "true" : undefined}>
              <div className="qrow-meta">
                <span className={`sdot ${m.cls}`} aria-hidden />
                <span className="qrow-who">{q.investigator}</span>
                <span className="mono muted">{q.case_id}</span>
                <span className="grow" />
                <span className="muted num">{timeAgo(q.created_at)}</span>
              </div>
              <div className="qrow-text">{q.text}</div>
              <div className="qrow-foot">
                {q.status === "processing"
                  ? <span className="micro processing-label">Agents working · {q.trace.length}/9</span>
                  : <VerdictTag plan={q.action_plan} size="xs" />}
                <span className="grow" />
                {q.status !== "processing" && q.status !== "blocked" && <span className="num muted small">{Math.round(c * 100)}%</span>}
                {q.status !== "processing" && <QCStamp qc={q.qc} compact />}
              </div>
              <span className="sr-only">{catLabel(q.category)} · {m.label}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
