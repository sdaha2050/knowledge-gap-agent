import type {
  Analysis, ChatResponse, ChatSamples, EvalSummary, QCSummary, GapCluster, Health, KBArticle, Question, ResolveResponse, ReviewResponse,
  SimulatorStatus, StreamEventMap, StreamEventType,
} from "./types";
import { STREAM_EVENTS } from "./types";
import { createMockBackend } from "./mock";

export type EventHandler = <T extends StreamEventType>(type: T, data: StreamEventMap[T]) => void;

export interface Backend {
  mock: boolean;
  health(): Promise<Health>;
  questions(limit?: number): Promise<Question[]>;
  ask(body: { text: string; investigator?: string; case_id?: string }): Promise<Question>;
  gaps(): Promise<GapCluster[]>;
  resolveGap(id: string, body: { answer: string; title?: string; resolved_by?: string }): Promise<ResolveResponse>;
  reviewGap(id: string, body: { reviewer: string; approve: boolean; note?: string }): Promise<ReviewResponse>;
  feedback(id: string, body: { helpful: boolean; note?: string }): Promise<Question>;
  analysis(): Promise<Analysis>;
  chat(body: { message: string; session_id?: string; case_id?: string }): Promise<ChatResponse>;
  chatSamples(): Promise<ChatSamples>;
  qc(): Promise<QCSummary>;
  qcReview(id: string, body: { verdict: "correct" | "incorrect"; reviewer: string; note?: string }): Promise<unknown>;
  kb(): Promise<KBArticle[]>;
  evals(): Promise<EvalSummary>;
  simStart(interval_sec?: number): Promise<unknown>;
  simStop(): Promise<unknown>;
  simStatus(): Promise<SimulatorStatus>;
  reset(): Promise<unknown>;
  /** Subscribe to the live event stream. Returns an unsubscribe function. */
  subscribe(onEvent: EventHandler, onConnection: (connected: boolean) => void): () => void;
}

async function j<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!res.ok) {
    // Surface FastAPI's {"detail": "..."} so guardrail messages (e.g. two-person rule) reach the UI.
    let detail = "";
    try { const b = await res.json(); detail = typeof b?.detail === "string" ? b.detail : ""; } catch { /* not json */ }
    throw new Error(detail || `${init?.method || "GET"} ${path} -> ${res.status}`);
  }
  return (await res.json()) as T;
}
const post = <T>(path: string, body?: unknown) =>
  j<T>(path, { method: "POST", body: body === undefined ? "{}" : JSON.stringify(body) });

function createHttpBackend(): Backend {
  return {
    mock: false,
    health: () => j<Health>("/api/health"),
    questions: (limit = 50) => j<Question[]>(`/api/questions?limit=${limit}`),
    ask: (body) => post<Question>("/api/questions", body),
    gaps: () => j<GapCluster[]>("/api/gaps"),
    resolveGap: (id, body) => post<ResolveResponse>(`/api/gaps/${encodeURIComponent(id)}/resolve`, body),
    reviewGap: (id, body) => post<ReviewResponse>(`/api/gaps/${encodeURIComponent(id)}/review`, body),
    feedback: (id, body) => post<Question>(`/api/questions/${encodeURIComponent(id)}/feedback`, body),
    analysis: () => j<Analysis>("/api/analysis"),
    chat: (body) => post<ChatResponse>("/api/chat", body),
    chatSamples: () => j<ChatSamples>("/api/chat/samples"),
    qc: () => j<QCSummary>("/api/qc"),
    qcReview: (id, body) => post(`/api/qc/${encodeURIComponent(id)}`, body),
    kb: () => j<KBArticle[]>("/api/kb"),
    evals: () => j<EvalSummary>("/api/evals"),
    simStart: (interval_sec) => post("/api/simulator/start", interval_sec ? { interval_sec } : {}),
    simStop: () => post("/api/simulator/stop"),
    simStatus: () => j<SimulatorStatus>("/api/simulator/status"),
    reset: () => post("/api/reset"),
    subscribe(onEvent, onConnection) {
      let es: EventSource | null = null;
      let closed = false;
      let retry: number | undefined;
      let delay = 1000;
      const connect = () => {
        if (closed) return;
        es = new EventSource("/api/stream");
        es.onopen = () => { delay = 1000; onConnection(true); };
        es.onerror = () => {
          onConnection(false);
          // Manual reconnect with backoff (covers cases where the browser gives up).
          es?.close();
          if (!closed) {
            retry = window.setTimeout(connect, delay);
            delay = Math.min(delay * 2, 10000);
          }
        };
        for (const type of STREAM_EVENTS) {
          es.addEventListener(type, (ev) => {
            try {
              onEvent(type, JSON.parse((ev as MessageEvent).data));
            } catch (e) {
              console.warn("bad SSE payload", type, e);
            }
          });
        }
      };
      connect();
      return () => { closed = true; window.clearTimeout(retry); es?.close(); };
    },
  };
}

const useMock = new URLSearchParams(window.location.search).get("mock") === "1";
export const backend: Backend = useMock ? createMockBackend() : createHttpBackend();
