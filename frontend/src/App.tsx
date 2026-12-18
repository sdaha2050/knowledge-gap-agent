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

  const onResolve = async (id: string, answer: string, title?: string) => {
    const r = await backend.resolveGap(id, { answer, title });
    setGaps((l) => upsert(l, r.cluster));
    setKb((l) => upsert(l, r.article));
    setQuestions((l) => r.reanswered.reduce((acc, q) => upsert(acc, q), l));
    setHlGap(r.cluster.id);
    setHlKb(r.article.id);
    window.setTimeout(() => { setHlGap(null); setHlKb(null); }, 4000);
    showToast(`Learned! ${r.reanswered.length} question${r.reanswered.length === 1 ? "" : "s"} re-answered from new ${r.article.id}`);
    backend.evals().then(setEvals).catch(() => undefined);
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
        <Trace q={selected} following={following} />
        <Gaps gaps={gaps} highlightId={hlGap} onResolve={onResolve} />
      </main>
      <Bottom kb={kb} evals={evals} questions={questions} highlightKb={hlKb} />
      <footer className="footer muted small">
        Knowledge Gap Agent · multi-agent RAG with guardrails, self-evals and continuous learning from SME answers
      </footer>
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}
