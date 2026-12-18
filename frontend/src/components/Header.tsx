import type { Health, SimulatorStatus } from "../types";

type Props = {
  health: Health | null;
  connected: boolean;
  sim: SimulatorStatus | null;
  mock: boolean;
  busy: boolean;
  onToggleSim: () => void;
  onReset: () => void;
};

export function Header({ health, connected, sim, mock, busy, onToggleSim, onReset }: Props) {
  return (
    <header className="header">
      <div className="brand">
        <div className="logo">KG</div>
        <div>
          <h1>Knowledge Gap Agent</h1>
          <p className="tagline">
            Investigators ask mid-case questions → 8 AI agents answer from SOPs in seconds instead of a SIM ticket;
            recurring unanswered questions go to a named owner, and a Verifier agent checks every new SOP.
          </p>
        </div>
      </div>
      <div className="header-actions">
        {mock && <span className="badge badge-mock" title="Running on the in-browser mock (?mock=1)">MOCK DATA</span>}
        {health ? (
          <span className={`badge ${health.llm ? "badge-llm" : "badge-offline"}`}
            title={health.llm ? "Drafter uses Claude" : "Deterministic retrieval + templates, no API key needed"}>
            {health.llm ? "LLM: Claude" : "Offline mode (no LLM)"}
          </span>
        ) : (
          <span className="badge badge-offline">Backend…</span>
        )}
        <a className="btn btn-analysis" href="#analysis" title="Top questions, gaps, owners & verification">📊 Analysis ↓</a>
        <button className={`btn ${sim?.running ? "btn-stop" : "btn-start"}`} onClick={onToggleSim} disabled={busy || !health}
          title="Simulated investigators raise questions every few seconds">
          {sim?.running ? "■ Stop simulator" : "▶ Start simulator"}
        </button>
        <button className="btn btn-ghost" onClick={onReset} disabled={busy || !health} title="Reseed demo data">
          ↺ Reset
        </button>
        <span className="conn" title={connected ? "Live stream connected" : "Connecting to live stream"}>
          <span className={`dot ${connected ? "dot-on" : "dot-off"}`} />
          {connected ? "Live" : "Connecting…"}
        </span>
      </div>
    </header>
  );
}
