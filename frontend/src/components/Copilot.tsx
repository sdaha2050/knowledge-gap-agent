import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowUp, ChevronRight, CircleDashed, Eraser, ListChecks, ShieldCheck, ShieldExclamationPoint } from "lucide-react";
import { backend } from "../api";
import type { ChatSamples, GapCluster, Question } from "../types";
import { catLabel, slaText } from "../util";
import { Pipeline } from "./Trace";
import { ActionVerdict } from "./Verdict";

type Msg =
  | { id: string; role: "user"; text: string; ts: number }
  | { id: string; role: "assistant"; kind: "answer" | "help" | "smalltalk" | "error"; message: string; question?: Question; suggestions: string[] };

const KEY = "kga.copilot.v1";
const COPILOT = "You (Copilot)";

function load(): { msgs: Msg[]; session?: string; caseId?: string } {
  try { return JSON.parse(sessionStorage.getItem(KEY) || "") as { msgs: Msg[] }; } catch { return { msgs: [] }; }
}

type Props = {
  questions: Question[]; gaps: GapCluster[]; disabled: boolean;
  pendingPrompt: string | null; onPromptConsumed: () => void;
  onFeedback: (id: string, helpful: boolean) => Promise<void>;
  onOpenGaps: () => void;
};

export function Copilot({ questions, gaps, disabled, pendingPrompt, onPromptConsumed, onFeedback, onOpenGaps }: Props) {
  const initial = useMemo(load, []);
  const [msgs, setMsgs] = useState<Msg[]>(initial.msgs || []);
  const [session, setSession] = useState<string | undefined>(initial.session);
  const [caseId, setCaseId] = useState<string | undefined>(initial.caseId);
  const [text, setText] = useState("");
  const [sending, setSending] = useState<{ since: string } | null>(null);
  const [samples, setSamples] = useState<ChatSamples>({});
  const [group, setGroup] = useState<string>("");
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { backend.chatSamples().then((s) => { setSamples(s); setGroup(Object.keys(s)[0] || ""); }).catch(() => undefined); }, []);
  useEffect(() => {
    try { sessionStorage.setItem(KEY, JSON.stringify({ msgs: msgs.slice(-40), session, caseId })); } catch { /* private mode */ }
  }, [msgs, session, caseId]);
  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" }); }, [msgs.length, sending]);

  const byId = useMemo(() => new Map(questions.map((q) => [q.id, q])), [questions]);
  // The question currently running for this conversation (agent_step events stream into App state).
  const live = sending ? questions.find((q) => q.investigator === COPILOT && q.status === "processing" && q.created_at >= sending.since) : undefined;

  const send = async (raw: string) => {
    const v = raw.trim();
    if (!v || sending) return;
    setText("");
    setMsgs((m) => [...m, { id: `u${Date.now()}`, role: "user", text: v, ts: Date.now() }]);
    setSending({ since: new Date(Date.now() - 2000).toISOString().slice(0, 19) });
    try {
      const r = await backend.chat({ message: v, session_id: session, case_id: caseId });
      if (r.session_id) setSession(r.session_id);
      if (r.case_id) setCaseId(r.case_id);
      setMsgs((m) => [...m, { id: `a${Date.now()}`, role: "assistant", kind: r.reply_type, message: r.message, question: r.question ?? undefined, suggestions: r.suggestions }]);
    } catch (e) {
      setMsgs((m) => [...m, { id: `e${Date.now()}`, role: "assistant", kind: "error", message: `Could not reach the agents: ${(e as Error).message}`, suggestions: [] }]);
    } finally {
      setSending(null);
      input.current?.focus();
    }
  };

  useEffect(() => {
    if (pendingPrompt && !disabled) { onPromptConsumed(); void send(pendingPrompt); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingPrompt, disabled]);

  const answers = msgs.flatMap((m) => (m.role === "assistant" && m.question ? [byId.get(m.question.id) || m.question] : []));
  const last = answers[answers.length - 1];
  const qcPass = answers.filter((q) => q.qc?.status === "pass").length;
  const hot = gaps.filter((g) => ["escalated", "reopened", "open"].includes(g.status)).sort((a, b) => b.count - a.count).slice(0, 4);
  const groups = Object.keys(samples);

  return (
    <div className="page page-copilot">
      <section className="convo" aria-label="Copilot conversation">
        <div className="convo-scroll" ref={scroller} aria-live="polite">
          {msgs.length === 0 && (
            <div className="copilot-empty">
              <picture className="orb" aria-hidden>
                <source srcSet="/img/copilot-orb.webp" type="image/webp" />
                <img src="/img/copilot-orb.png" alt="" />
              </picture>
              <div className="micro eyebrow">T&amp;S Copilot</div>
              <h1>What are you deciding on?</h1>
              <p className="muted">Ask like you'd ask a senior investigator. You get an Action Verdict: what to do now, what not to do, and the SOP behind it. If no SOP covers it, the gap goes to its owner and you get safe interim steps.</p>
              <div className="sample-groups">
                {groups.map((g) => (
                  <div key={g} className="sample-group">
                    <h2 className="micro">{g}</h2>
                    {samples[g].slice(0, 2).map((s) => (
                      <button key={s} className="sample-chip" onClick={() => void send(s)} disabled={disabled || !!sending}>
                        <span>{s}</span><ChevronRight size={14} aria-hidden />
                      </button>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          )}
          {msgs.map((m) => m.role === "user" ? (
            <div key={m.id} className="msg msg-user"><div className="bubble">{m.text}</div></div>
          ) : (
            <div key={m.id} className="msg msg-ai">
              <div className="ai-mark" aria-hidden><ListChecks size={14} /></div>
              <div className="ai-body">
                {m.question ? (
                  <ActionVerdict q={byId.get(m.question.id) || m.question} onFeedback={onFeedback} onFollowUp={(s) => void send(s)} suggestions={m.suggestions}>
                    <details className="trace-disclosure">
                      <summary><ChevronRight size={13} aria-hidden className="chev" /> View agent trace <span className="micro muted num">{(byId.get(m.question.id) || m.question).trace.length} steps</span></summary>
                      <Pipeline q={byId.get(m.question.id) || m.question} dense />
                    </details>
                  </ActionVerdict>
                ) : (
                  <div className={`ai-text ${m.kind === "error" ? "error" : ""}`}>
                    <p>{m.message}</p>
                    {m.suggestions.length > 0 && (
                      <div className="followups">{m.suggestions.map((s) => <button key={s} className="chip-btn" onClick={() => void send(s)}>{s}</button>)}</div>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
          {sending && (
            <div className="msg msg-ai">
              <div className="ai-mark working" aria-hidden><ListChecks size={14} /></div>
              <div className="ai-body">
                <div className="working-card">
                  <div className="micro">Agents working{live ? ` · ${live.trace.length}/9` : ""}</div>
                  {live ? <Pipeline q={live} dense /> : <div className="shimmer" aria-label="Thinking" />}
                </div>
              </div>
            </div>
          )}
        </div>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); void send(text); }}>
          <textarea ref={input} rows={2} value={text} onChange={(e) => setText(e.target.value)} disabled={disabled}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(text); } }}
            placeholder="Describe the case: what happened, the evidence, prior strikes…" aria-label="Message Copilot" />
          <div className="composer-row">
            <span className="micro muted">{caseId ? <>Case <span className="mono">{caseId}</span></> : "New case"} · Enter to send · Shift+Enter for a new line</span>
            <span className="grow" />
            {msgs.length > 0 && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setMsgs([]); setCaseId(undefined); setSession(undefined); }} aria-label="Start a new conversation">
                <Eraser size={14} aria-hidden /> New case
              </button>
            )}
            <button className="btn btn-primary btn-sm" disabled={disabled || !!sending || !text.trim()} aria-label="Send">
              <ArrowUp size={14} aria-hidden /> Ask
            </button>
          </div>
        </form>
      </section>

      <aside className="ctx" aria-label="Case context">
        <section className="ctx-sec">
          <h2 className="micro">Current case</h2>
          {last ? (
            <dl className="ctx-dl">
              <div><dt className="micro">Case</dt><dd className="mono">{last.case_id}</dd></div>
              <div><dt className="micro">Category</dt><dd>{catLabel(last.category)}</dd></div>
              <div><dt className="micro">Urgency</dt><dd className={`urg urg-${last.urgency}`}>{last.urgency.toUpperCase()}</dd></div>
            </dl>
          ) : <p className="muted small">Starts with your first question. Follow-ups stay on the same case.</p>}
        </section>
        <section className="ctx-sec">
          <h2 className="micro">QC for this conversation</h2>
          {answers.length ? (
            <div className="ctx-qc">
              <span className={`qcbig ${qcPass === answers.length ? "tone-ok" : "tone-warn"}`}>
                {qcPass === answers.length ? <ShieldCheck size={16} aria-hidden /> : <ShieldExclamationPoint size={16} aria-hidden />}
                <span className="num">{qcPass}/{answers.length}</span>
              </span>
              <span className="muted small">answers passed all 6 automated checks. About 1 in 5 also goes to a human QA audit.</span>
            </div>
          ) : <p className="muted small">Every answer is checked for grounding, citations, guardrails, thresholds, the human-review rule and PII.</p>}
        </section>
        <section className="ctx-sec">
          <h2 className="micro">Suggested questions</h2>
          <div className="seg seg-wrap" role="tablist">
            {groups.map((g) => <button key={g} role="tab" aria-selected={group === g} className={group === g ? "active" : ""} onClick={() => setGroup(g)}>{g}</button>)}
          </div>
          <ul className="ctx-samples">
            {(samples[group] || []).map((s) => (
              <li key={s}><button className="link-row" onClick={() => void send(s)} disabled={disabled || !!sending}>{s}</button></li>
            ))}
          </ul>
        </section>
        <section className="ctx-sec">
          <h2 className="micro">Open gaps you may hit</h2>
          {hot.length === 0 && <p className="muted small">No open gaps right now.</p>}
          <ul className="ctx-gaps">
            {hot.map((g) => {
              const sla = slaText(g);
              return (
                <li key={g.id}>
                  <button className="link-row" onClick={onOpenGaps}>
                    <CircleDashed size={13} aria-hidden className="hold-ic" />
                    <span className="ctx-gap-main"><b>{g.label}</b><span className="muted small">{g.owner?.name} · {g.owner?.team}</span></span>
                    {sla && <span className={`sla ${sla.cls}`}>{sla.text}</span>}
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      </aside>
    </div>
  );
}
