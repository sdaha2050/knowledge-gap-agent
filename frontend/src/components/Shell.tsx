import { useEffect, useRef, useState } from "react";
import type { LucideIcon } from "lucide-react";
import { BookOpen, ChartColumn, CircleDashed, Command, MessageSquareText, Network, Pause, Play, Radar, RotateCcw } from "lucide-react";
import type { Health, SimulatorStatus } from "../types";

export type Route = "command" | "copilot" | "gaps" | "analysis" | "knowledge" | "architecture";

export const NAV: { id: Route; label: string; icon: LucideIcon }[] = [
  { id: "command", label: "Command Center", icon: Radar },
  { id: "copilot", label: "Copilot", icon: MessageSquareText },
  { id: "gaps", label: "Knowledge Gaps", icon: CircleDashed },
  { id: "analysis", label: "Analysis & QC", icon: ChartColumn },
  { id: "knowledge", label: "Knowledge Base", icon: BookOpen },
  { id: "architecture", label: "Architecture & Goal", icon: Network },
];

export function LogoMark({ size = 28 }: { size?: number }) {
  // A tiny constellation with one amber-ringed void: the product idea in 28px.
  const dots: [number, number, number][] = [[6, 9, 1.6], [12, 5, 1.2], [19, 8, 1.8], [24, 14, 1.2], [8, 18, 1.3], [14, 23, 1.7], [22, 22, 1.2], [4, 13, 1]];
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden>
      <g stroke="rgba(232,237,242,.28)" strokeWidth=".6">
        <line x1="6" y1="9" x2="12" y2="5" /><line x1="12" y1="5" x2="19" y2="8" /><line x1="19" y1="8" x2="24" y2="14" />
        <line x1="6" y1="9" x2="8" y2="18" /><line x1="8" y1="18" x2="14" y2="23" /><line x1="14" y1="23" x2="22" y2="22" />
      </g>
      {dots.map(([x, y, r], i) => <circle key={i} cx={x} cy={y} r={r} fill={i % 3 === 1 ? "#E8EDF2" : "#38F5C8"} />)}
      <circle cx="16" cy="15" r="3.6" fill="none" stroke="#F5B83D" strokeWidth=".9" strokeDasharray="1.6 1.4" />
    </svg>
  );
}

export function Rail({ route, onNavigate, badges }: { route: Route; onNavigate: (r: Route) => void; badges: Partial<Record<Route, number>> }) {
  return (
    <nav className="rail" aria-label="Primary">
      <a className="rail-logo" href="#/command" aria-label="Knowledge Gap Agent home"><LogoMark /></a>
      <ul>
        {NAV.map(({ id, label, icon: Icon }) => (
          <li key={id}>
            <button className={`rail-btn ${route === id ? "active" : ""}`} onClick={() => onNavigate(id)}
              aria-label={label} aria-current={route === id ? "page" : undefined}>
              <Icon size={19} strokeWidth={1.75} aria-hidden />
              {!!badges[id] && <span className="rail-badge num">{badges[id]! > 99 ? "99+" : badges[id]}</span>}
              <span className="tip" role="tooltip">{label}</span>
            </button>
          </li>
        ))}
      </ul>
    </nav>
  );
}

type TopProps = {
  route: Route; health: Health | null; connected: boolean; sim: SimulatorStatus | null; mock: boolean; busy: boolean;
  onToggleSim: () => void; onReset: () => void; onCommand: (text: string) => void;
};

export function TopBar({ route, health, connected, sim, mock, busy, onToggleSim, onReset, onCommand }: TopProps) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); ref.current?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const label = NAV.find((n) => n.id === route)?.label ?? "";
  const live = connected && !!health;
  const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
  return (
    <header className="topbar">
      <div className="tb-title">
        <span className="tb-product">Knowledge Gap Agent</span>
        <span className="tb-sep" aria-hidden>/</span>
        <span className="tb-page">{label}</span>
      </div>
      <form className="cmdk" role="search" onSubmit={(e) => { e.preventDefault(); const v = text.trim(); if (v) { onCommand(v); setText(""); ref.current?.blur(); } }}>
        <Command size={14} aria-hidden className="cmdk-icon" />
        <input ref={ref} value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask Copilot a case question…" aria-label="Ask Copilot" />
        <kbd>{isMac ? "⌘" : "Ctrl"} K</kbd>
      </form>
      <div className="tb-right">
        <span className={`env-pill ${health?.llm ? "env-llm" : ""}`} title={health?.llm ? "Drafter polishes wording with Claude" : "Deterministic agents, no API key needed"}>
          {mock ? "MOCK DATA" : health?.llm ? "CLAUDE" : "OFFLINE MODE"}
        </span>
        <span className={`live ${live ? "on" : ""}`} title={live ? "Live event stream connected" : "Reconnecting"}>
          <span className="live-dot" aria-hidden /> {live ? "LIVE" : "RECONNECTING"}
        </span>
        <button className={`btn btn-ghost btn-sm ${sim?.running ? "sim-on" : ""}`} onClick={onToggleSim} disabled={busy || !health}
          aria-label={sim?.running ? "Pause simulated investigator traffic" : "Start simulated investigator traffic"}>
          {sim?.running ? <Pause size={14} aria-hidden /> : <Play size={14} aria-hidden />}
          Simulator <span className="num muted">{sim?.generated ?? 0}</span>
        </button>
        <button className="btn btn-ghost btn-sm" onClick={onReset} disabled={busy || !health} aria-label="Reset demo data">
          <RotateCcw size={14} aria-hidden /> Reset
        </button>
      </div>
    </header>
  );
}
