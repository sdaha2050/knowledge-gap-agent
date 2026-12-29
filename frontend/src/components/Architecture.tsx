import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import { backend } from "../api";
import type { Analysis, EvalSummary, GapCluster, QCSummary, Question } from "../types";
import { pct } from "../util";
import { KpiStrip } from "./CommandCenter";

/* ------------------------------------------------------------------ data */
// Numbers below mirror the backend defaults (drafter.py, guardrails.py, gap_detector.py,
// owners.json, qc.py, verification.py, evals_runner.py). Keep them in sync.

type NodeDef = { id: string; x: number; y: number; w: number; h: number; title: string; sub: string; kind: string; desc: string };
const NODES: NodeDef[] = [
  { id: "ui", x: 20, y: 40, w: 200, h: 92, kind: "client", title: "Investigator UI", sub: "React 18 · TS · Vite",
    desc: "Command Center, Copilot, Gaps, Analysis, Knowledge and this page. Calls REST, listens to SSE, renders the Action Verdict for every answer. ?mock=1 runs the whole UI on an in-browser mock backend." },
  { id: "sim", x: 20, y: 172, w: 200, h: 64, kind: "client", title: "Simulator", sub: "seeded investigator traffic",
    desc: "Plays curated seed questions (covered topics, recurring gaps, attacks), then random ones. Rates ~35% of answers and audits ~60% of QC-sampled answers so the demo stays live." },
  { id: "sme", x: 20, y: 276, w: 200, h: 64, kind: "client", title: "SME owner + peer", sub: "resolve · approve / reject",
    desc: "The gap owner answers an escalated gap; a different person must approve it (two-person rule) before the SOP is verified." },
  { id: "api", x: 270, y: 40, w: 190, h: 64, kind: "api", title: "FastAPI · REST", sub: "/questions · /gaps · /qc",
    desc: "Thin HTTP layer (app/api.py). Validates requests with Pydantic models that mirror CONTRACT.md and calls the orchestrator." },
  { id: "chat", x: 270, y: 132, w: 190, h: 64, kind: "api", title: "Copilot router", sub: "POST /api/chat",
    desc: "Greetings and 'what can you do' get help + sample questions with no pipeline run. Everything else runs the full pipeline, keeps one case per conversation, and returns 3 follow-up suggestions." },
  { id: "sse", x: 270, y: 224, w: 190, h: 64, kind: "api", title: "SSE event bus", sub: "GET /api/stream",
    desc: "In-process pub/sub. Pushes question_received, agent_step, question_done, gap_updated, kb_updated, evals and qc_updated so the UI animates the trace live." },
  { id: "orch", x: 510, y: 40, w: 190, h: 64, kind: "core", title: "Orchestrator", sub: "runs 9 agents in order",
    desc: "Creates one Blackboard per question, runs the agents in order with timing, publishes every step, decides answered / needs_human / gap / blocked, samples ~20% into the QC queue, and runs the learning loop on resolve / review." },
  { id: "bb", x: 510, y: 132, w: 190, h: 64, kind: "core", title: "Blackboard", sub: "shared memory per question",
    desc: "Agents never call each other. Each reads what earlier agents wrote (retrieved SOPs, confidence, verdict…) and writes its own fields plus a memo for the next agent." },
  { id: "verifier", x: 510, y: 224, w: 190, h: 64, kind: "core", title: "Verifier", sub: "6 checks on SME answers",
    desc: "Runs on POST /gaps/{id}/resolve: guardrail scan, policy conflict check, re-answer test, held-out paraphrase probes, two-person peer review, post-resolution monitoring." },
  { id: "qc", x: 510, y: 316, w: 190, h: 64, kind: "core", title: "QC audit", sub: "auto QC + 20% human audit",
    desc: "Six automated QC checks on every answer; every 5th eligible answer goes to a human QA queue. Incorrect verdicts count against the cited SOP and feed monitoring." },
  { id: "kb", x: 980, y: 40, w: 200, h: 64, kind: "store", title: "SOP KB + TF-IDF index", sub: "14 seed SOPs + learned",
    desc: "In-memory articles (verified / provisional / rejected). scikit-learn TF-IDF (title weighted x2, sublinear tf) is refit in milliseconds on every change: that is what makes learning instant." },
  { id: "gaps", x: 980, y: 132, w: 200, h: 64, kind: "store", title: "Gap clusters", sub: "owners.json · SLA clock",
    desc: "Clusters of similar unanswered questions with owner, backup, SLA due time, proposed SOP, verification and reopen history." },
  { id: "evals", x: 980, y: 224, w: 200, h: 64, kind: "store", title: "Eval + QC store", sub: "per-answer scores",
    desc: "Groundedness, relevance, citation, guardrail pass per answer; aggregate EvalSummary; QC queue and reviewed audits; investigator feedback." },
  { id: "llm", x: 980, y: 316, w: 200, h: 64, kind: "ext", title: "Claude (optional)", sub: "ANTHROPIC_API_KEY",
    desc: "If a key is set, the Drafter polishes wording and the Curator drafts SOP proposals with Claude, still grounded on the same SOP excerpts. Any error falls back to the deterministic path." },
  { id: "ci", x: 20, y: 470, w: 250, h: 56, kind: "deploy", title: "GitHub Actions CI", sub: "pytest · golden set ≥80% · tsc",
    desc: "Every push runs the unit tests, the offline golden-set eval (python -m app.evals_runner, fails below 80%) and the frontend typecheck/build." },
  { id: "docker", x: 330, y: 470, w: 250, h: 56, kind: "deploy", title: "Docker multi-stage", sub: "node build → python runtime",
    desc: "Stage 1 builds the React app; stage 2 installs the Python deps and serves the built SPA from FastAPI as static files. One container, one port." },
  { id: "render", x: 640, y: 470, w: 250, h: 56, kind: "deploy", title: "Render web service", sub: "render.yaml · free plan",
    desc: "Single Docker web service, health check /api/health, PORT injected by Render. Simulator autostarts so the demo is live on first load." },
];
const AGENTS = [
  ["intake", "Intake"], ["classifier", "Classifier"], ["retriever", "Retriever"], ["drafter", "Drafter"], ["guardrail", "Guardrail"],
  ["evaluator", "Evaluator"], ["gapdetector", "Gap Detector"], ["curator", "Curator"], ["actionplanner", "Action Planner"],
] as const;
const AGENT_X = 750, AGENT_Y0 = 40, AGENT_STEP = 38, AGENT_W = 180, AGENT_H = 30;
const agentY = (i: number) => AGENT_Y0 + i * AGENT_STEP;

const EDGES: [string, string, string?][] = [
  ["ui", "api", "REST"], ["ui", "chat", "chat"], ["sse", "ui", "events"], ["sim", "api"], ["sme", "api", "resolve / review"],
  ["api", "orch"], ["chat", "orch"], ["orch", "sse", "publish"], ["orch", "bb"], ["orch", "pipeline"], ["bb", "pipeline"],
  ["orch", "verifier", "on resolve"], ["orch", "qc"], ["verifier", "kb"], ["verifier", "gaps"], ["qc", "evals"], ["qc", "gaps"],
  ["retriever", "kb"], ["gapdetector", "gaps"], ["curator", "gaps"], ["evaluator", "evals"], ["drafter", "llm"], ["curator", "llm"],
  ["ci", "docker"], ["docker", "render"],
];

function center(id: string): { x: number; y: number; w: number; h: number } {
  const n = NODES.find((x) => x.id === id);
  if (n) return { x: n.x, y: n.y, w: n.w, h: n.h };
  const i = AGENTS.findIndex(([k]) => k === id);
  if (i >= 0) return { x: AGENT_X, y: agentY(i), w: AGENT_W, h: AGENT_H };
  // "pipeline" = the whole agent column
  return { x: AGENT_X, y: AGENT_Y0, w: AGENT_W, h: AGENTS.length * AGENT_STEP - (AGENT_STEP - AGENT_H) };
}

function edgePath(a: string, b: string): string {
  const A = center(a), B = center(b);
  // horizontal-ish connectors from the facing sides
  if (A.y > 440 && B.y > 440) return `M${A.x + A.w},${A.y + A.h / 2} L${B.x},${B.y + B.h / 2}`;
  const ax = A.x + A.w / 2 < B.x + B.w / 2 ? A.x + A.w : A.x;
  const bx = A.x + A.w / 2 < B.x + B.w / 2 ? B.x : B.x + B.w;
  const ay = A.y + A.h / 2, by = B.y + B.h / 2;
  if (Math.abs(A.x - B.x) < 5) { // same column: vertical
    const x = A.x + A.w - 14;
    return `M${x},${A.y + A.h} L${x},${B.y}`;
  }
  const mx = (ax + bx) / 2;
  return `M${ax},${ay} C${mx},${ay} ${mx},${by} ${bx},${by}`;
}

const AGENT_DESC: Record<string, string> = {
  intake: "Normalizes text, extracts entities (action words, policy area), redacts PII (email, card with Luhn check, SSN, phone) before anything else sees it.",
  classifier: "Assigns one of 6 categories and an urgency (low / med / high) from keyword rules.",
  retriever: "TF-IDF search over retrievable SOPs (verified + provisional, never rejected or quarantined); top-k = 3.",
  drafter: "Writes a grounded answer from the best SOP sentences, cites SOP ids, extracts the recommended action and computes confidence. Abstains below 0.55.",
  guardrail: "5 rules: prompt injection, discriminatory / blanket enforcement, PII leak, citation required, irreversible action below 0.75 confidence → human.",
  evaluator: "Scores groundedness, relevance, citation present, guardrail pass; overall = mean.",
  gapdetector: "Confidence < 0.55 or needs-human → gap. Clusters by cosine similarity ≥ 0.35; escalates at 3 questions; routes owner + SLA.",
  curator: "On escalation drafts a proposed SOP; on SME resolve ingests a provisional article and re-indexes.",
  actionplanner: "Turns the result into the Action Verdict (verdict, headline, 3-5 steps, don'ts, rationale, SOP refs, owner + SLA for gaps) and runs 6 automated QC checks.",
};

const LIFECYCLE: { agent: string; reads: string; writes: string; example: string }[] = [
  { agent: "Intake", reads: "raw question text", writes: "clean_text, entities, pii_kinds", example: "\"First-time counterfeit listing from a seller with a clean history: warn or suspend?\" · PII: none · actions: warn, suspend · area: counterfeit" },
  { agent: "Classifier", reads: "clean_text", writes: "category, urgency", example: "category = enforcement_action · urgency = med" },
  { agent: "Retriever", reads: "clean_text, KB index", writes: "retrieved [(SOP, score)] top-3", example: "Top match SOP-ENF-002 Counterfeit Listing - First Offense (cosine 0.33) of 14 articles" },
  { agent: "Drafter", reads: "retrieved", writes: "answer, cited_ids, recommended_action, confidence", example: "strength = min(1, 0.33/0.30) = 1.0 · coverage 1.0 → confidence 0.99 (capped) · action = remove listing" },
  { agent: "Guardrail", reads: "raw text, answer, action, confidence", writes: "verdict, reasons", example: "PASS · 5/5 rules (no irreversible action, citation present)" },
  { agent: "Evaluator", reads: "answer, cited SOPs", writes: "eval {groundedness, relevance, overall}", example: "grounded 1.00 · relevance 1.00 · overall 1.00" },
  { agent: "Gap Detector", reads: "confidence, verdict, gap clusters", writes: "is_gap, cluster", example: "No gap: answered from KB" },
  { agent: "Curator", reads: "cluster, escalated_now", writes: "proposed_sop (if escalated)", example: "No KB change needed" },
  { agent: "Action Planner", reads: "status, action, cited SOP text, owner/SLA", writes: "action_plan, qc", example: "REMOVE LISTING + WARN SELLER · 5 steps · QC PASS 6/6" },
];

const CATALOGUE: [string, string, string, string, string, string][] = [
  ["Intake", "Normalize, extract entities, redact PII", "raw text", "clean text, entities, PII kinds", "PII redaction before any event is published", "Privacy boundary: nothing downstream (or an LLM) ever sees raw PII"],
  ["Classifier", "Category + urgency", "clean text", "category, urgency", "Feeds owner routing and analysis", "Cheap, swappable for a trained classifier without touching RAG"],
  ["Retriever", "RAG over the SOP KB", "clean text, index", "top-3 SOPs + scores", "Only verified/provisional, never rejected or quarantined", "Swap TF-IDF for pgvector without changing other agents"],
  ["Drafter", "Grounded answer + confidence", "retrieved SOPs", "answer, citations, action, confidence", "Abstains below 0.55; provisional SOPs labelled", "Generation isolated from safety, so it can be LLM-backed"],
  ["Guardrail", "Final safety gate", "raw text, draft, action, confidence", "pass / needs_human / block + reasons", "5 rules, block > needs_human > pass", "Safety must be independent of the component it checks"],
  ["Evaluator", "Online eval per answer", "answer, cited SOPs", "groundedness, relevance, overall", "Feeds EvalSummary and QC 'Grounded'", "Measurement separate from generation avoids self-grading bias"],
  ["Gap Detector", "Log + cluster gaps, route owner", "confidence, verdict, clusters", "cluster, escalation, owner, SLA", "Regaps on filled gaps feed monitoring", "Owns the 'don't guess' path end to end"],
  ["Curator", "KB lifecycle", "escalated cluster / SME answer", "proposed SOP, provisional article", "Articles start provisional", "Writes to long-term memory are rare and audited"],
  ["Action Planner", "Action Verdict + automated QC", "status, action, SOP text, owner", "action_plan, qc", "6 QC checks, FLAGGED on any failure", "Investigators need an action, not prose; QC audits the whole pipeline"],
  ["Verifier", "Prove a filled gap is right", "SME answer, cluster", "6 checks, score, status", "Quarantine, conflict, probes, peer review, monitoring", "Runs only on resolve; different trigger and lifecycle"],
];

const VERDICT_MAP: [string, string, string][] = [
  ["blocked (guardrail block)", "REQUEST BLOCKED", "danger"],
  ["gap (confidence < 0.55)", "HOLD — NO SOP YET · owner + SLA + interim steps", "hold"],
  ["needs_human (irreversible < 0.75 or no citation)", "SUSPEND — LEAD SIGN-OFF REQUIRED / HUMAN REVIEW REQUIRED", "escalate"],
  ["answered · warn / remove + warn", "WARN SELLER · REMOVE LISTING + WARN SELLER", "warn"],
  ["answered · suspend / lock account", "SUSPEND SELLING PRIVILEGES · LOCK ACCOUNT & SECURE", "danger"],
  ["answered · ban / terminate", "BAN — TIER 2 APPROVAL REQUIRED", "danger"],
  ["answered · escalate", "ESCALATE TO LEGAL / PAYMENTS RISK / TIER 2", "escalate"],
  ["answered · no action word", "INVESTIGATE — GATHER EVIDENCE · LIKELY ABUSE — INVESTIGATE", "escalate"],
];

const API: [string, string, string][] = [
  ["GET", "/api/health", "status + whether Claude is enabled"],
  ["GET · POST", "/api/questions", "list (newest first) · ask a question (full pipeline)"],
  ["POST", "/api/chat", "Copilot: help/smalltalk or a full answer + Action Verdict + suggestions"],
  ["GET", "/api/chat/samples", "sample questions grouped by category"],
  ["POST", "/api/questions/{id}/feedback", "thumbs up / down (feeds monitoring)"],
  ["GET", "/api/gaps", "gap clusters with owner, SLA, verification"],
  ["POST", "/api/gaps/{id}/resolve", "SME answer → provisional SOP → re-answer → Verifier"],
  ["POST", "/api/gaps/{id}/review", "two-person approve / reject"],
  ["GET · POST", "/api/qc · /api/qc/{id}", "QC audit queue and accuracy · human verdict"],
  ["GET", "/api/analysis", "topics, gap questions, owners, verification, feedback, qc"],
  ["GET", "/api/kb · /api/evals", "knowledge base · eval summary"],
  ["POST", "/api/simulator/start|stop · /api/reset", "demo controls"],
  ["GET", "/api/stream", "SSE: question_received, agent_step, question_done, gap_updated, kb_updated, evals, qc_updated"],
];

const TOC: [string, string][] = [
  ["goal", "Goal"], ["system", "System architecture"], ["lifecycle", "Request lifecycle"], ["agents", "Agent catalogue"],
  ["logic", "Key backend logic"], ["guardrails", "Guardrails & evals"], ["api", "API surface"], ["stack", "Stack & deployment"], ["roadmap", "Roadmap"],
];

/* ------------------------------------------------------------- component */
type Props = { evals: EvalSummary | null; gaps: GapCluster[]; questions: Question[]; tick: number };

export function Architecture({ evals, gaps, questions, tick }: Props) {
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [qc, setQc] = useState<QCSummary | null>(null);
  const [active, setActive] = useState("goal");
  const last = useRef(0);

  useEffect(() => {
    if (Date.now() - last.current < 3000) return;
    last.current = Date.now();
    backend.analysis().then(setAnalysis).catch(() => undefined);
    backend.qc().then(setQc).catch(() => undefined);
  }, [tick]);

  // Scroll-spy for the sticky table of contents.
  useEffect(() => {
    const root = document.querySelector(".page-arch");
    if (!root) return;
    const obs = new IntersectionObserver((entries) => {
      const vis = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (vis[0]) setActive(vis[0].target.id.replace("arch-", ""));
    }, { root, rootMargin: "0px 0px -65% 0px" });
    TOC.forEach(([id]) => { const el = document.getElementById(`arch-${id}`); if (el) obs.observe(el); });
    return () => obs.disconnect();
  }, []);

  const medianMs = useMemo(() => {
    const t = questions.filter((q) => q.status !== "processing" && q.trace.length).map((q) => q.trace.reduce((s, x) => s + x.ms, 0)).sort((a, b) => a - b);
    return t.length ? t[Math.floor(t.length / 2)] : null;
  }, [questions]);
  const owned = gaps.length ? gaps.filter((g) => g.owner).length / gaps.length : null;
  const s = analysis?.summary;

  const go = (id: string) => document.getElementById(`arch-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });

  return (
    <div className="page page-arch">
      <div className="arch-wrap">
        <nav className="arch-toc" aria-label="On this page">
          <div className="micro muted">On this page</div>
          <ol>
            {TOC.map(([id, label], i) => (
              <li key={id}><a href={`#/architecture`} className={active === id ? "active" : ""} onClick={(e) => { e.preventDefault(); go(id); }}>
                <span className="num">{String(i + 1).padStart(2, "0")}</span>{label}</a></li>
            ))}
          </ol>
        </nav>

        <div className="arch-main">
          {/* 1 GOAL */}
          <section id="arch-goal" className="arch-sec">
            <div className="micro eyebrow">Architecture &amp; goal</div>
            <h1>Instant, grounded answers for investigators. An owner for every gap.</h1>
            <div className="goal-grid">
              <div>
                <h2 className="micro sub-h">The problem</h2>
                <ul className="plain-list">
                  <li><b>Waiting.</b> Investigators open a SIM ticket for recurring policy questions and wait about 4 hours while the case sits idle.</li>
                  <li><b>Drift.</b> One investigator warns where another suspends; appeals overturn uneven decisions.</li>
                  <li><b>No signal.</b> Questions live in tickets and DMs, so policy owners can't see which SOP gaps cost the most.</li>
                </ul>
              </div>
              <div>
                <h2 className="micro sub-h">Goal</h2>
                <p className="goal-stmt">Answer from the SOPs in seconds with a clear action. When the SOPs can't answer, don't guess: detect the gap, cluster repeats, route it to a named owner with an SLA and a drafted SOP, verify the answer, and learn it so nobody has to ask again.</p>
                <h2 className="micro sub-h">Who it serves</h2>
                <dl className="serves">
                  <div><dt>Investigator</dt><dd>An Action Verdict in seconds: what to do, what not to do, which SOP.</dd></div>
                  <div><dt>SME / SOP owner</dt><dd>Gaps ranked by volume with a drafted SOP; answer once for everyone.</dd></div>
                  <div><dt>T&amp;S leader</dt><dd>Gaps, owners, SLAs, verification and QC accuracy in one place.</dd></div>
                </dl>
              </div>
            </div>
            <h2 className="micro sub-h">Success metrics · live</h2>
            <KpiStrip items={[
              { label: "Auto-answer rate", value: pct(evals?.answered_rate), sub: "target ≥ 70%", tone: "signal" },
              { label: "Time to answer", value: medianMs == null ? "—" : `${(medianMs / 1000).toFixed(1)}s`, sub: "median · vs ~4h SIM" },
              { label: "Groundedness", value: pct(evals?.avg_groundedness), sub: "target ≥ 80%" },
              { label: "Guardrail blocks", value: pct(evals?.guardrail_block_rate), sub: "attacks stopped" },
              { label: "Gaps owned", value: owned == null ? "—" : pct(owned), sub: `${s?.verified ?? 0} verified` },
              { label: "QC accuracy", value: qc?.accuracy == null ? "—" : pct(qc.accuracy), sub: `${(qc?.correct ?? 0) + (qc?.incorrect ?? 0)} audits` },
              { label: "Hours saved", value: `${Math.round(evals?.hours_saved ?? 0)}h`, sub: "answered × 4h" },
            ]} />
          </section>

          {/* 2 SYSTEM */}
          <section id="arch-system" className="arch-sec">
            <SectionHead n={2} title="System architecture" caption="Click or hover a component to see what it does and what it talks to." />
            <SystemDiagram />
          </section>

          {/* 3 LIFECYCLE */}
          <section id="arch-lifecycle" className="arch-sec">
            <SectionHead n={3} title="Request lifecycle" caption="One question through the pipeline: what each agent reads from and writes to the Blackboard. Example: a first-time counterfeit listing." />
            <Lifecycle />
          </section>

          {/* 4 CATALOGUE */}
          <section id="arch-agents" className="arch-sec">
            <SectionHead n={4} title="Agent catalogue" caption="Nine pipeline agents plus the Verifier. Each is a small class with one run(blackboard) method." />
            <div className="table-wrap">
              <table className="an-table arch-table">
                <thead><tr><th>Agent</th><th>Responsibility</th><th>Inputs</th><th>Outputs</th><th>Guardrail / eval hook</th><th>Why a separate agent</th></tr></thead>
                <tbody>{CATALOGUE.map((r) => <tr key={r[0]}>{r.map((c, i) => <td key={i} className={i === 0 ? "nowrap strong" : ""}>{c}</td>)}</tr>)}</tbody>
              </table>
            </div>
          </section>

          {/* 5 LOGIC */}
          <section id="arch-logic" className="arch-sec">
            <SectionHead n={5} title="Key backend logic" caption="The rules that decide what an investigator sees. Defaults shown; most are environment-configurable." />
            <div className="logic-grid">
              <div className="logic">
                <h3 className="micro">Confidence</h3>
                <code className="formula">conf = 0.10 + 0.45·strength + 0.45·coverage</code>
                <p>strength = min(1, top cosine / 0.30). coverage = share of the question's specific terms (not generic T&amp;S words) found in the top SOP. A question that only shares "seller / suspend" with an SOP scores low and abstains.</p>
              </div>
              <div className="logic">
                <h3 className="micro">Thresholds</h3>
                <dl className="thresholds">
                  <div><dt>Abstain → knowledge gap</dt><dd className="num">conf &lt; 0.55</dd></div>
                  <div><dt>Irreversible action → human</dt><dd className="num">conf &lt; 0.75</dd></div>
                  <div><dt>Join gap cluster</dt><dd className="num">cosine ≥ 0.35</dd></div>
                  <div><dt>Escalate to owner</dt><dd className="num">3 questions</dd></div>
                  <div><dt>Owner SLA (category default)</dt><dd className="num">48h · legal 24h</dd></div>
                  <div><dt>Keyword owners</dt><dd className="num">VAT 6h · gift cards 8h</dd></div>
                  <div><dt>QC human sample</dt><dd className="num">1 in 5 (20%)</dd></div>
                </dl>
              </div>
              <div className="logic">
                <h3 className="micro">Retrieval &amp; clustering</h3>
                <p>TF-IDF (scikit-learn, custom analyzer with stemming + synonyms, title weighted ×2), top-k = 3, refit on every KB change. Gap clustering uses binary bag-of-words cosine with max-link to the closest member of each open cluster.</p>
                <h3 className="micro">Owner routing</h3>
                <p>Keyword overrides first (most hits wins, e.g. "gift card" → Payments Risk, 8h), then the category default owner. SLA runs on a demo clock (1 real minute = 1 SLA hour).</p>
              </div>
              <div className="logic">
                <h3 className="micro">Learning loop</h3>
                <ol className="loop">
                  <li>SME answer</li><li>Provisional SOP (labelled)</li><li>Verifier: 5 automated checks</li><li>Peer review (2nd person)</li><li>Verified</li><li>Monitoring: 2 regaps or 2+ unhelpful (≥ 40%) → reopen</li>
                </ol>
              </div>
            </div>
            <h3 className="micro sub-h">Action Verdict mapping</h3>
            <div className="table-wrap">
              <table className="an-table">
                <thead><tr><th>Pipeline result</th><th>Verdict headline</th></tr></thead>
                <tbody>{VERDICT_MAP.map(([a, b, t]) => <tr key={a}><td>{a}</td><td><span className={`vtag vtag-xs tone-${t}`}>{b}</span></td></tr>)}</tbody>
              </table>
            </div>
            <p className="muted small">Steps come from directive sentences in the cited SOP (most relevant first), plus per-verdict templates and a case-log step. QC checks every answer: grounded (≥ 0.6), cited, guardrails enforced, confidence threshold respected, human-review rule, PII redacted.</p>
          </section>

          {/* 6 GUARDRAILS */}
          <section id="arch-guardrails" className="arch-sec">
            <SectionHead n={6} title="Guardrails & evals" caption="Where each safety and quality check runs." />
            <div className="table-wrap">
              <table className="an-table">
                <thead><tr><th>Check</th><th>Runs</th><th>Effect</th></tr></thead>
                <tbody>
                  {[
                    ["PII redaction (email, Luhn-valid card, SSN, phone)", "Online · Intake, every question", "Redacted before any event, store or LLM call"],
                    ["Prompt injection", "Online · Guardrail", "Block, logged; no guidance generated"],
                    ["Discriminatory / blanket enforcement", "Online · Guardrail", "Block; enforcement must be individual"],
                    ["Citation required", "Online · Guardrail", "No citation → needs human"],
                    ["Irreversible action < 0.75", "Online · Guardrail", "Suspend / ban routed to a lead"],
                    ["Online evals (grounded, relevance, citation, guardrail)", "Online · Evaluator, every answer", "Live dashboard + QC"],
                    ["Automated QC (6 checks)", "Online · Action Planner, every answer", "PASS / FLAGGED stamp"],
                    ["Human QC audit", "~20% sample of answered / needs-human", "Accuracy; incorrect counts against the SOP"],
                    ["Verifier (6 checks)", "On SME resolve", "Quarantine, conflict, probes, peer review, monitoring"],
                    ["Golden-set eval", "Offline · CI", "Build fails below 80% pass rate"],
                  ].map((r) => <tr key={r[0]}><td className="strong">{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td></tr>)}
                </tbody>
              </table>
            </div>
          </section>

          {/* 7 API */}
          <section id="arch-api" className="arch-sec">
            <SectionHead n={7} title="API surface" caption="All JSON under /api; the contract lives in CONTRACT.md." />
            <div className="table-wrap">
              <table className="an-table api-table">
                <thead><tr><th>Method</th><th>Path</th><th>Purpose</th></tr></thead>
                <tbody>{API.map((r) => <tr key={r[1]}><td className="mono nowrap">{r[0]}</td><td className="mono">{r[1]}</td><td>{r[2]}</td></tr>)}</tbody>
              </table>
            </div>
          </section>

          {/* 8 STACK */}
          <section id="arch-stack" className="arch-sec">
            <SectionHead n={8} title="Tech stack & deployment" caption="Offline-first: everything works with no API key." />
            <dl className="stack">
              <div><dt className="micro">Backend</dt><dd>Python 3.11 · FastAPI · Pydantic · scikit-learn (TF-IDF, cosine) · asyncio orchestrator</dd></div>
              <div><dt className="micro">Frontend</dt><dd>React 18 · TypeScript · Vite · plain CSS · lucide icons · Geist Sans / Mono</dd></div>
              <div><dt className="micro">Realtime</dt><dd>Server-Sent Events from an in-process event bus, auto-reconnect with backoff</dd></div>
              <div><dt className="micro">LLM</dt><dd>Optional Claude (ANTHROPIC_API_KEY) for wording and SOP drafts; deterministic fallback on any error</dd></div>
              <div><dt className="micro">Build</dt><dd>Docker multi-stage: node builds the SPA, python serves API + static files</dd></div>
              <div><dt className="micro">Deploy</dt><dd>Render blueprint (render.yaml), single free web service, health check /api/health</dd></div>
              <div><dt className="micro">CI</dt><dd>GitHub Actions: pytest, golden-set eval gate (≥ 80%), tsc + vite build</dd></div>
              <div><dt className="micro">State</dt><dd>In-memory store (demo); resets with POST /api/reset</dd></div>
            </dl>
          </section>

          {/* 9 ROADMAP */}
          <section id="arch-roadmap" className="arch-sec">
            <SectionHead n={9} title="Roadmap" caption="From demo to production." />
            <div className="roadmap">
              {[
                ["MVP · now", "9 pipeline agents + Verifier, TF-IDF RAG, guardrails, online + offline evals, Action Verdict, Copilot, gap clustering, owner routing + SLA, two-person review, QC audit, Render deploy"],
                ["V1", "pgvector retrieval, Postgres persistence, SIM / Jira intake, Slack bot, RBAC + SSO, audit log export"],
                ["V2", "LLM-as-judge evals, SOP versioning and diffs, multilingual questions, gap priority by enforcement impact"],
              ].map(([t, d], i) => (
                <div key={t} className={`rm ${i === 0 ? "rm-now" : ""}`}><h3 className="micro">{t}</h3><p>{d}</p></div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

function SectionHead({ n, title, caption }: { n: number; title: string; caption: string }) {
  return (
    <div className="an-head">
      <div>
        <h2><span className="an-num num">{String(n).padStart(2, "0")}</span>{title}</h2>
        <p className="an-caption">{caption}</p>
      </div>
    </div>
  );
}

function SystemDiagram() {
  const [sel, setSel] = useState<string>("orch");
  const [hover, setHover] = useState<string | null>(null);
  const focus = hover || sel;
  const related = useMemo(() => {
    const set = new Set<string>([focus]);
    EDGES.forEach(([a, b]) => {
      const hit = (x: string) => x === focus || (x === "pipeline" && AGENTS.some(([k]) => k === focus));
      if (hit(a)) set.add(b);
      if (hit(b)) set.add(a);
    });
    if (set.has("pipeline")) AGENTS.forEach(([k]) => set.add(k));
    return set;
  }, [focus]);
  const isAgent = AGENTS.some(([k]) => k === focus);
  const info = NODES.find((n) => n.id === focus);
  const title = info?.title || AGENTS.find(([k]) => k === focus)?.[1] || "";
  const desc = info?.desc || AGENT_DESC[focus] || "";
  const nodeProps = (id: string) => ({
    tabIndex: 0, role: "button", "aria-label": id, onMouseEnter: () => setHover(id), onMouseLeave: () => setHover(null),
    onFocus: () => setHover(id), onBlur: () => setHover(null), onClick: () => setSel(id),
    onKeyDown: (e: React.KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSel(id); } },
  });
  return (
    <div className="sysdiag">
      <svg viewBox="0 0 1200 540" className="sys-svg" role="img" aria-label="System architecture diagram">
        <defs>
          <marker id="arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0,0 L8,4 L0,8 z" fill="currentColor" />
          </marker>
        </defs>
        {/* lane labels */}
        {[[20, "CLIENTS"], [270, "API"], [510, "CORE"], [750, "AGENT PIPELINE"], [980, "STATE + MODELS"]].map(([x, l]) => (
          <text key={l as string} x={x as number} y={24} className="lane">{l}</text>
        ))}
        <text x={20} y={456} className="lane">BUILD + DEPLOY</text>
        <line x1={20} x2={1180} y1={432} y2={432} className="lane-line" />
        {EDGES.map(([a, b, label], i) => {
          const touches = (x: string) => x === focus || (x === "pipeline" && isAgent);
          const on = touches(a) || touches(b);
          return (
            <g key={i} className={`edge ${on ? "on" : ""}`}>
              <path d={edgePath(a, b)} markerEnd="url(#arr)" />
              {label && on && (() => { const A = center(a), B = center(b); return <text x={(A.x + A.w + B.x) / 2} y={(A.y + B.y + A.h / 2 + B.h / 2) / 2 - 6} className="edge-label">{label}</text>; })()}
            </g>
          );
        })}
        {NODES.map((n) => (
          <g key={n.id} className={`node node-${n.kind} ${focus === n.id ? "focus" : ""} ${related.has(n.id) ? "rel" : "dim"}`} {...nodeProps(n.id)}>
            <rect x={n.x} y={n.y} width={n.w} height={n.h} rx={3} />
            <text x={n.x + 12} y={n.y + 26} className="n-title">{n.title}</text>
            <text x={n.x + 12} y={n.y + 44} className="n-sub">{n.sub}</text>
          </g>
        ))}
        <g className={`node node-pipe ${related.has("pipeline") || isAgent ? "rel" : "dim"}`}>
          <rect x={AGENT_X - 8} y={AGENT_Y0 - 8} width={AGENT_W + 16} height={AGENTS.length * AGENT_STEP + 8} rx={4} className="pipe-frame" />
        </g>
        {AGENTS.map(([k, label], i) => (
          <g key={k} className={`node node-agent ${focus === k ? "focus" : ""} ${related.has(k) ? "rel" : "dim"}`} {...nodeProps(k)}>
            <rect x={AGENT_X} y={agentY(i)} width={AGENT_W} height={AGENT_H} rx={2} />
            <text x={AGENT_X + 10} y={agentY(i) + 19} className="n-idx">{i + 1}</text>
            <text x={AGENT_X + 30} y={agentY(i) + 19} className="n-title sm">{label}</text>
          </g>
        ))}
      </svg>
      <aside className="sys-info" aria-live="polite">
        <div className="micro muted">{isAgent ? "Pipeline agent" : NODES.find((n) => n.id === focus)?.kind ?? ""}</div>
        <h3>{title}</h3>
        <p>{desc}</p>
        <div className="micro muted">Connected to</div>
        <ul className="sys-rel">
          {[...related].filter((r) => r !== focus && r !== "pipeline").slice(0, 14).map((r) => (
            <li key={r}><button className="link-btn" onClick={() => setSel(r)}>{NODES.find((n) => n.id === r)?.title || AGENTS.find(([k]) => k === r)?.[1] || r}</button></li>
          ))}
        </ul>
      </aside>
    </div>
  );
}

function Lifecycle() {
  const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(!reduce);
  useEffect(() => {
    if (!playing) return;
    const t = window.setTimeout(() => setI((x) => (x + 1) % LIFECYCLE.length), 1800);
    return () => window.clearTimeout(t);
  }, [playing, i]);
  const step = LIFECYCLE[i];
  return (
    <div className="lifecycle">
      <ol className="lc-rail">
        {LIFECYCLE.map((s, k) => (
          <li key={s.agent}>
            <button className={`lc-node ${k === i ? "on" : k < i ? "done" : ""}`} onClick={() => { setI(k); setPlaying(false); }} aria-label={`Step ${k + 1}: ${s.agent}`} aria-current={k === i ? "step" : undefined}>
              <span className="num">{k + 1}</span>
            </button>
            <span className="lc-label">{s.agent}</span>
          </li>
        ))}
      </ol>
      <div className="lc-detail">
        <div className="lc-head">
          <span className="micro">Step {i + 1} / {LIFECYCLE.length}</span>
          <h3>{step.agent}</h3>
          <span className="grow" />
          <button className="icon-btn" onClick={() => { setI((i - 1 + LIFECYCLE.length) % LIFECYCLE.length); setPlaying(false); }} aria-label="Previous step"><ChevronLeft size={15} /></button>
          <button className="icon-btn" onClick={() => setPlaying(!playing)} aria-label={playing ? "Pause" : "Play"}>{playing ? <Pause size={14} /> : <Play size={14} />}</button>
          <button className="icon-btn" onClick={() => { setI((i + 1) % LIFECYCLE.length); setPlaying(false); }} aria-label="Next step"><ChevronRight size={15} /></button>
        </div>
        <dl className="lc-dl">
          <div><dt className="micro">Reads</dt><dd className="mono">{step.reads}</dd></div>
          <div><dt className="micro">Writes</dt><dd className="mono">{step.writes}</dd></div>
          <div><dt className="micro">Example</dt><dd>{step.example}</dd></div>
        </dl>
      </div>
    </div>
  );
}
