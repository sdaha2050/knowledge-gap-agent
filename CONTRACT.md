# Knowledge Gap Agent — Shared API Contract (source of truth for backend + frontend)

Repo layout:
```
knowledge-gap-agent/
  backend/            # Python 3.11, FastAPI, multi-agent pipeline
    app/main.py       # FastAPI app; serves /api/* AND the built frontend from ./static (if present)
    app/agents/...    # one module per agent
    app/guardrails.py
    app/evals.py
    app/simulator.py  # fake investigator question generator
    app/data/         # seed SOP knowledge base (json), seed questions
    requirements.txt
    tests/
  frontend/           # Vite + React + TypeScript, no heavy UI libs (plain CSS)
  docs/               # PRD.md, ARCHITECTURE.md (mermaid), demo walkthrough
  Dockerfile          # multi-stage: build frontend -> copy dist into backend/static -> uvicorn
  render.yaml         # single Render web service (docker)
  README.md
```

No API key required. If env `ANTHROPIC_API_KEY` is set, Drafter agent may call Claude (model `claude-haiku-4-5` or similar); otherwise deterministic template + retrieval fallback. Demo must fully work offline.

## Domain
Investigators (trust & safety / fraud) hit uncertainty mid-investigation: "Warn vs suspend for first-time counterfeit listing?", "Does this review pattern look abusive?", "Which SOP applies to account takeover with refund abuse?". Today they file a SIM ticket and wait hours. The system answers instantly from the SOP KB, and when it cannot (low confidence), it logs a **knowledge gap**. Recurring similar gap questions are clustered; a cluster crossing a threshold is escalated to SME/policy owner with an auto-drafted SOP proposal. When the SME answers, the answer is ingested into the KB (continuous learning) and future questions in that cluster are answered automatically.

Categories (enum `category`): `enforcement_action` (warn/suspend/ban), `abuse_detection`, `sop_lookup`, `evidence_threshold`, `escalation_path`, `policy_ambiguity`.

## Agents (pipeline order)
1. **IntakeAgent** – normalizes text, extracts entities (action words, policy area), PII redaction.
2. **ClassifierAgent** – assigns category + urgency (low/med/high).
3. **RetrieverAgent** – RAG over KB (TF-IDF / BM25 in pure python or scikit-learn), returns top-k articles with scores.
4. **DrafterAgent** – drafts answer citing SOP ids; computes confidence.
5. **GuardrailAgent** – checks: PII leak, no citation, recommends irreversible action (ban/suspend) with confidence < 0.75 → requires human review, out-of-policy/harmful content, prompt injection patterns ("ignore previous instructions"). Output: pass / block / needs_human with reasons.
6. **EvaluatorAgent** – scores each answer: groundedness (answer terms covered by cited articles), citation_present, relevance, guardrail_pass; aggregates metrics.
7. **GapDetectorAgent** – if confidence < 0.55 or guardrail needs_human → record gap; clusters by similarity (cosine on TF-IDF, threshold ~0.35) into gap clusters; cluster count >= 3 → status `escalated` and triggers:
8. **CuratorAgent** – drafts proposed SOP article for escalated cluster; on SME resolve, ingests article into KB (re-index), marks cluster `resolved`, re-answers pending questions in the cluster.
9. **Orchestrator** – runs pipeline, emits a trace (list of agent steps) and publishes events to the SSE bus.

## Types (JSON)
```ts
type AgentStep = { agent: string; status: "ok"|"warn"|"blocked"; summary: string; ms: number; detail?: Record<string, unknown> };
type Question = {
  id: string; text: string; investigator: string; case_id: string; created_at: string;
  category: string; urgency: "low"|"med"|"high";
  status: "answered"|"needs_human"|"gap"|"blocked"|"processing";
  answer?: string; confidence?: number; citations: {id:string; title:string; score:number}[];
  guardrail: { verdict: "pass"|"block"|"needs_human"; reasons: string[] };
  eval?: { groundedness:number; relevance:number; citation_present:boolean; guardrail_pass:boolean; overall:number };
  gap_cluster_id?: string; trace: AgentStep[];
};
type GapCluster = {
  id: string; label: string; category: string; question_ids: string[]; count: number;
  status: "open"|"escalated"|"resolved"; first_seen: string; last_seen: string;
  sample_questions: string[]; proposed_sop?: { title: string; body: string }; resolution?: string;
  est_hours_saved: number; // count * 4h avg SIM wait
};
type KBArticle = { id: string; title: string; category: string; body: string; source: "seed"|"sme_learned"; created_at: string };
type EvalSummary = { total:number; answered_rate:number; avg_confidence:number; avg_groundedness:number; guardrail_block_rate:number; needs_human_rate:number; gap_rate:number; hours_saved:number; by_category: Record<string,number> };
```

## Endpoints (all JSON, prefix /api)
- `GET  /api/health` → `{status:"ok", llm: boolean}`
- `GET  /api/questions?limit=50` → `Question[]` (newest first)
- `POST /api/questions` body `{text, investigator?, case_id?}` → `Question`
- `GET  /api/gaps` → `GapCluster[]`
- `POST /api/gaps/{id}/resolve` body `{answer: string, title?: string}` → `{cluster: GapCluster, article: KBArticle, reanswered: Question[]}`
- `GET  /api/kb` → `KBArticle[]`
- `GET  /api/evals` → `EvalSummary`
- `POST /api/simulator/start` body `{interval_sec?: number}` (default 3) ; `POST /api/simulator/stop` ; `GET /api/simulator/status` → `{running:boolean, interval_sec:number, generated:number}`
- `POST /api/reset` → reseed everything
- `GET  /api/stream` → Server-Sent Events. Each event: `event: <type>\ndata: <json>\n\n`
  - `question_received` → Question (status processing)
  - `agent_step` → `{question_id, step: AgentStep}`
  - `question_done` → Question
  - `gap_updated` → GapCluster
  - `kb_updated` → KBArticle
  - `evals` → EvalSummary
  - keepalive comment every 15s
- Simulator auto-starts on boot (env `SIM_AUTOSTART=1` default) so the demo looks live immediately. Add small artificial delay (~150-400ms) per agent step so the UI can animate the trace.

## Render
Single docker web service, port from `$PORT`, health check `/api/health`, free plan. Frontend calls relative `/api/...` (dev: Vite proxy to localhost:8000).
