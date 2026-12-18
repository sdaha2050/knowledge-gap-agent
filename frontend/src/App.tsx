import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { backend, type EventHandler } from "./api";
import type { EvalSummary, GapCluster, Health, KBArticle, Question, SimulatorStatus } from "./types";
import { Header } from "./components/Header";
import { Kpis } from "./components/Kpis";
import { Feed } from "./components/Feed";
import { Trace } from "./components/Trace";
import { Gaps } from "./components/Gaps";
import { Bottom } from "./components/Bottom";
import { HowItWorks } from "./components/HowItWorks";

const MAX_Q = 100;

function upsert<T extends { id: string }>(list: T[], item: T, prepend = true): T[] {
  const i = list.findIndex((x) => x.id === item.id);
  if (i === -1) return prepend ? [item, ...list] : [...list, item];
  const copy = list.slice();
  copy[i] = item;
  return copy;
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [connected, setConnected] = useState(false);
  const [sim, setSim] = useState<SimulatorStatus | null>(null);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [gaps, setGaps] = useState<GapCluster[]>([]);
  const [kb, setKb] = useState<KBArticle[]>([]);
  const [evals, setEvals] = useState<EvalSummary | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null); // null => follow latest
  const [toast, setToast] = useState<string | null>(null);
  const [hlGap, setHlGap] = useState<string | null>(null);
  const [hlKb, setHlKb] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [analysisTick, setAnalysisTick] = useState(0);
  const pendingAsk = useRef<string | null>(null);
  const toastTimer = useRef<number>();

  const showToast = (msg: string) => {
    setToast(msg);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4500);
  };

  const loadAll = useCallback(async () => {
    try {
      const h = await backend.health();
      setHealth(h);
    } catch {
      setHealth(null);
      return false;
    }
    const results = await Promise.allSettled([
      backend.questions(50), backend.gaps(), backend.kb(), backend.evals(), backend.simStatus(),
    ]);
    const [q, g, k, e, s] = results;
    if (q.status === "fulfilled") setQuestions(q.value);
    if (g.status === "fulfilled") setGaps(g.value);
    if (k.status === "fulfilled") setKb(k.value);
    if (e.status === "fulfilled") setEvals(e.value);
    if (s.status === "fulfilled") setSim(s.value);
    return true;
  }, []);

  // Initial load, retried until the backend answers.
  useEffect(() => {
    let stop = false;
    let t: number | undefined;
    const attempt = async () => {
      const ok = await loadAll();
      if (!ok && !stop) t = window.setTimeout(attempt, 3000);
    };
    void attempt();
    return () => { stop = true; window.clearTimeout(t); };
  }, [loadAll]);

  // Live stream.
  useEffect(() => {
    const onEvent: EventHandler = (type, data) => {
      if (type === "question_done" || type === "gap_updated" || type === "kb_updated") setAnalysisTick((t) => t + 1);
      switch (type) {
        case "question_received": {
          const q = data as Question;
          setQuestions((l) => upsert(l, { ...q, trace: q.trace || [] }).slice(0, MAX_Q));
          if (pendingAsk.current && q.text.trim() === pendingAsk.current) {
            pendingAsk.current = null;
            setSelectedId(q.id);
          }
          break;
        }
        case "agent_step": {
          const { question_id, step } = data as { question_id: string; step: Question["trace"][number] };
          setQuestions((l) => l.map((q) => {
            if (q.id !== question_id) return q;
            const trace = (q.trace || []).filter((s) => s.agent !== step.agent);
            return { ...q, trace: [...trace, step] };
          }));
          break;
        }
        case "question_done":
          setQuestions((l) => upsert(l, data as Question).slice(0, MAX_Q));
          break;
        case "gap_updated":
          setGaps((l) => upsert(l, data as GapCluster));
          break;
        case "kb_updated":
          setKb((l) => upsert(l, data as KBArticle));
          break;
        case "evals":
          setEvals(data as EvalSummary);
          break;
      }
    };
    let wasConnected = false;
    const unsub = backend.subscribe(onEvent, (c) => {
      setConnected(c);
      if (c && !wasConnected) void loadAll(); // resync after (re)connect
      wasConnected = c;
    });
    return unsub;
  }, [loadAll]);

  // SLA countdowns are computed server-side: refresh gaps periodically so "time left / OVERDUE" stays current.
  useEffect(() => {
    const t = window.setInterval(() => {
      backend.gaps().then(setGaps).catch(() => undefined);
    }, 10000);
    return () => window.clearInterval(t);
  }, []);

  const following = selectedId === null || !questions.some((q) => q.id === selectedId);
  const selected = useMemo(
    () => (following ? questions[0] : questions.find((q) => q.id === selectedId)) || null,
    [questions, selectedId, following],
  );

  const onAsk = async (text: string) => {
    pendingAsk.current = text.trim();
    try {
      const q = await backend.ask({ text, investigator: "You (live demo)" });
      setQuestions((l) => {
        // Don't overwrite a streamed version that has more trace than the response.
        const cur = l.find((x) => x.id === q.id);
        if (cur && cur.status === "processing" && q.status === "processing") return l;
        return upsert(l, q).slice(0, MAX_Q);
      });
      setSelectedId(q.id);
    } catch (e) {
      showToast(`Could not submit question: ${(e as Error).message}`);
    } finally {
      pendingAsk.current = null;
    }
  };

  const onResolve = async (id: string, answer: string, title?: string, resolvedBy?: string) => {
    const r = await backend.resolveGap(id, { answer, title, resolved_by: resolvedBy });
    setGaps((l) => upsert(l, r.cluster));
    setKb((l) => upsert(l, r.article));
    setQuestions((l) => r.reanswered.reduce((acc, q) => upsert(acc, q), l));
    setHlGap(r.cluster.id);
    setHlKb(r.article.id);
    window.setTimeout(() => { setHlGap(null); setHlKb(null); }, 4000);
    const v = r.cluster.verification;
    const score = v ? ` · verification ${Math.round(v.score * 100)}% (${v.status.replace("_", " ")})` : "";
    showToast(`Learned (provisional)! ${r.reanswered.length} question${r.reanswered.length === 1 ? "" : "s"} re-answered from ${r.article.id}${score} — needs a peer reviewer`);
    backend.evals().then(setEvals).catch(() => undefined);
    setAnalysisTick((t) => t + 1);
  };

  const onReview = async (id: string, reviewer: string, approve: boolean, note?: string) => {
    const r = await backend.reviewGap(id, { reviewer, approve, note });
    setGaps((l) => upsert(l, r.cluster));
    setKb((l) => upsert(l, r.article));
    setHlGap(r.cluster.id);
    window.setTimeout(() => setHlGap(null), 4000);
    showToast(approve
      ? `${reviewer} approved ${r.article.id} — gap verified (${Math.round((r.cluster.verification?.score || 0) * 100)}%)`
      : `${reviewer} rejected ${r.article.id} — withdrawn from the KB, gap reopened for ${r.cluster.owner?.name || "the owner"}`);
    setAnalysisTick((t) => t + 1);
  };

  const onFeedback = async (qid: string, helpful: boolean) => {
    try {
      const q = await backend.feedback(qid, { helpful });
      setQuestions((l) => upsert(l, q));
    } catch (e) {
      showToast(`Feedback failed: ${(e as Error).message}`);
      throw e;
    }
  };

  const onToggleSim = async () => {
    setBusy(true);
    try {
      if (sim?.running) await backend.simStop(); else await backend.simStart(3);
      setSim(await backend.simStatus());
    } catch (e) {
      showToast(`Simulator error: ${(e as Error).message}`);
    } finally { setBusy(false); }
  };

  const onReset = async () => {
    setBusy(true);
    try {
      await backend.reset();
      setQuestions([]); setGaps([]); setKb([]); setEvals(null); setSelectedId(null);
      await loadAll();
      showToast("Demo data reset");
    } catch (e) {
      showToast(`Reset failed: ${(e as Error).message}`);
    } finally { setBusy(false); }
  };

  return (
    <div className="app">
      <Header health={health} connected={connected} sim={sim} mock={backend.mock} busy={busy} onToggleSim={onToggleSim} onReset={onReset} />
      {!health && (
        <div className="banner">Connecting to the agent backend… (retrying every 3s). Tip: add <code>?mock=1</code> to the URL for an offline UI demo.</div>
      )}
      <HowItWorks />
      <Kpis evals={evals} gaps={gaps} />
      <main className="grid">
        <Feed questions={questions} selectedId={selected?.id ?? null} following={following}
          onSelect={setSelectedId} onFollow={() => setSelectedId(null)} onAsk={onAsk} disabled={!health} />
        <Trace q={selected} following={following} onFeedback={onFeedback} />
        <Gaps gaps={gaps} highlightId={hlGap} onResolve={onResolve} onReview={onReview} />
      </main>
      <Bottom kb={kb} evals={evals} questions={questions} highlightKb={hlKb} analysisTick={analysisTick} />
      <footer className="footer muted small">
        Knowledge Gap Agent · multi-agent RAG with guardrails, self-evals and continuous learning from SME answers
      </footer>
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}
