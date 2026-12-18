import { useState } from "react";
import type { Question } from "../types";
import { STATUS_META, catLabel, frac, timeAgo } from "../util";

const SAMPLES = [
  "Warn or suspend for a first-time counterfeit listing?",
  "Does a burst of 5-star reviews from new accounts look abusive?",
  "Which SOP applies to account takeover with refund abuse?",
  "Seller asks buyers to pay in crypto off-platform — what action?",
];

type Props = {
  questions: Question[];
  selectedId: string | null;
  following: boolean;
  onSelect: (id: string) => void;
  onFollow: () => void;
  onAsk: (text: string) => Promise<void>;
  disabled: boolean;
};

export function Feed({ questions, selectedId, following, onSelect, onFollow, onAsk, disabled }: Props) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const submit = async (t: string) => {
    const v = t.trim();
    if (!v || sending) return;
    setSending(true);
    try {
      await onAsk(v);
      setText("");
    } finally {
      setSending(false);
    }
  };
  return (
    <section className="panel feed">
      <div className="panel-head">
        <h2><span className="step-num">1</span> Live Investigator Questions</h2>
        {!following && <button className="link" onClick={onFollow}>Follow live ↻</button>}
      </div>
      <form className="ask" onSubmit={(e) => { e.preventDefault(); void submit(text); }}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask like an investigator… e.g. warn vs suspend?"
          disabled={disabled || sending} aria-label="Ask a question" />
        <button className="btn btn-primary" disabled={disabled || sending || !text.trim()}>{sending ? "Asking…" : "Ask"}</button>
      </form>
      <div className="samples">
        {SAMPLES.map((s) => (
          <button key={s} className="sample" disabled={disabled || sending} onClick={() => void submit(s)} title="Ask this">{s}</button>
        ))}
      </div>
      <div className="feed-list">
        {questions.length === 0 && <div className="empty">{disabled ? "Connecting to backend…" : "Waiting for the first question…"}</div>}
        {questions.map((q) => {
          const m = STATUS_META[q.status] || STATUS_META.processing;
          const c = frac(q.confidence);
          return (
            <button key={q.id} className={`qcard ${q.id === selectedId ? "selected" : ""} ${m.cls}`} onClick={() => onSelect(q.id)}>
              <div className="qcard-top">
                <span className="who">{q.investigator}</span>
                <span className="case">{q.case_id}</span>
                <span className="ago">{timeAgo(q.created_at)}</span>
              </div>
              <div className="qtext">{q.text}</div>
              <div className="qcard-bottom">
                <span className={`chip cat-${q.category}`}>{catLabel(q.category)}</span>
                {q.urgency === "high" && <span className="chip chip-urgent">High urgency</span>}
                <span className={`status ${m.cls}`}>{m.label}</span>
              </div>
              <div className="confbar" title={`Confidence ${Math.round(c * 100)}%`}>
                <div className="confbar-fill" style={{ width: q.status === "processing" ? "0%" : `${c * 100}%` }} />
                <span className="confbar-label">{q.status === "processing" ? "" : `${Math.round(c * 100)}% confident`}</span>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
