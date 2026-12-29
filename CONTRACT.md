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
9. **ActionPlannerAgent** – last pipeline step (app/action_planner.py + app/qc.py): builds the `action_plan` (Action Verdict) from the final status, the Drafter's recommended action, the cited SOP text, guardrail reasons and (for gaps) the cluster owner + SLA; then runs the 6 automated QC checks (`qc`).
10. **VerifierAgent** – not per question: runs on `POST /api/gaps/{id}/resolve` and checks the SME answer (6 checks, see below). Its steps are returned in `ResolveResponse.trace` and appended to each re-answered question's `trace`.
10. **Orchestrator** – runs pipeline, emits a trace (list of agent steps) and publishes events to the SSE bus.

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
  action_plan?: ActionPlan; qc?: QCResult;
  feedback: { helpful_votes: number; unhelpful_votes: number; notes: string[] };   // investigator 👍/👎
};
type ActionPlan = {   // the Action Verdict: what the investigator should do next
  verdict: "warn"|"suspend"|"ban"|"remove_listing"|"escalate"|"investigate"|"hold_no_sop"|"human_review"|"blocked"|"no_action";
  headline: string;              // mono-caps verb phrase: "WARN SELLER", "SUSPEND — LEAD SIGN-OFF REQUIRED", "ESCALATE TO LEGAL", "HOLD — NO SOP YET", "REQUEST BLOCKED"
  severity: "low"|"med"|"high"|"critical";
  steps: string[];               // 3-5 imperative "do this now" steps (directive SOP sentences first)
  dont: string[];                // 1-2 guard lines
  rationale: string;             // 1-2 sentences citing SOP ids
  sop_refs: string[];
  owner?: {name: string; team: string}; sla_due?: string; interim?: string;   // knowledge gaps (and needs_human with a cluster)
};
// Mapping: blocked → blocked; gap → hold_no_sop (+ owner, SLA, interim); needs_human → human_review
// ("<ACTION> — LEAD SIGN-OFF REQUIRED" for irreversible actions); answered → from recommended_action
// (warn/remove+warn → warn, remove listing → remove_listing, suspend/lock account → suspend, ban/terminate → ban,
// escalate → escalate, reinstate → no_action, none → investigate).
type QCResult = { status: "pass"|"flagged"; checks: {name: string; passed: boolean; detail: string}[] };
// checks in order: "Grounded" (groundedness ≥ 0.6), "Cited", "Guardrails", "Confidence threshold" (abstained below 0.55),
// "Human-review rule" (irreversible action < 0.75 routed to a human), "PII redacted". Any failure → "flagged".
type Owner = { name: string; team: string; backup: string; sla_hours: number; routed_by: string };
type VerificationCheck = { name: string; passed: boolean; state: "pass"|"fail"|"pending"; detail: string };
type Verification = {
  status: "verified"|"pending_review"|"at_risk"|"failed"|"reopened"; score: number;   // passed / 6
  checks: VerificationCheck[];  // names in order: "Guardrail scan", "Policy conflict check", "Re-answer test",
                                // "Held-out paraphrase probes", "Two-person peer review", "Post-resolution monitoring"
  article_id?: string; resolved_by?: string; reviewer?: string; review_note?: string; verified_by?: string; verified_at?: string;
  coverage: { pending: number; answered_citing: number; conf_before: number|null; conf_after: number|null };
  probes: { text: string; answered: boolean; cites_article: boolean; confidence: number }[];
  conflicts: string[];   // conflicting SOP ids
  monitoring: { later_questions: number; answered: number; regaps: number; helpful_votes: number; unhelpful_votes: number };
};
type GapCluster = {
  id: string; label: string; category: string; question_ids: string[]; count: number;
  status: "open"|"escalated"|"pending_review"|"resolved"|"reopened"; first_seen: string; last_seen: string;
  sample_questions: string[]; proposed_sop?: { title: string; body: string }; resolution?: string;
  est_hours_saved: number; // count * 4h avg SIM wait
  owner?: Owner; assigned_at?: string; sla_due?: string;          // routed on creation (owners.json)
  overdue: boolean;                       // computed: unresolved and now > sla_due
  sla_remaining_hours: number|null;       // computed, demo-clock hours (negative = overdue); null once answered
  resolved_by?: string; resolved_at?: string; time_to_resolve_hours?: number;  // demo-clock hours
  reopened_count: number; article_id?: string; verification?: Verification;
};
type KBArticle = { id: string; title: string; category: string; body: string; source: "seed"|"sme_learned"; created_at: string;
  status: "verified"|"provisional"|"rejected"; owner?: string; quarantined: boolean;
  qc_incorrect: number };   // human QC audits that marked an answer citing this SOP incorrect
type EvalSummary = { total:number; answered_rate:number; avg_confidence:number; avg_groundedness:number; guardrail_block_rate:number; needs_human_rate:number; gap_rate:number; hours_saved:number; by_category: Record<string,number> };
```

## Endpoints (all JSON, prefix /api)
- `GET  /api/health` → `{status:"ok", llm: boolean}`
- `GET  /api/questions?limit=50` → `Question[]` (newest first)
- `POST /api/questions` body `{text, investigator?, case_id?}` → `Question`
- `GET  /api/gaps` → `GapCluster[]`
- `POST /api/gaps/{id}/resolve` body `{answer: string, title?: string, resolved_by?: string}` (default resolver = owner name) → `{cluster: GapCluster, article: KBArticle, reanswered: Question[], trace: AgentStep[]}`. Only for open/escalated/reopened clusters (else 409). Article is created `provisional`, cluster becomes `pending_review`, Verifier runs.
- `POST /api/gaps/{id}/review` body `{reviewer: string, approve: boolean, note?: string}` → `{cluster, article}`. 400 if reviewer == resolved_by (two-person rule); 409 if cluster not `pending_review` or approving an answer that failed the guardrail scan. Approve → article `verified`, cluster `resolved`. Reject → article `rejected` (removed from retrieval), cluster `reopened` (same owner, fresh SLA), answers that cited it are re-run.
- `POST /api/questions/{id}/feedback` body `{helpful: boolean, note?: string}` → `Question` (publishes `question_done`, `evals`, and `gap_updated` if the answer cites a learned article).
- `POST /api/chat` body `{message, session_id?, case_id?}` → `{reply_type: "answer"|"help"|"smalltalk", question?: Question, message, suggestions: string[3], session_id, case_id}`. Greetings / "help" / "what can you do" → help message + 3 sample questions, no pipeline run. Everything else runs the full pipeline (same as POST /api/questions, investigator `"You (Copilot)"`, one case id per session unless `case_id` is given) and returns the Question with `action_plan` + `qc` and 3 contextual follow-ups.
- `GET  /api/chat/samples` → `{"Enforcement decisions": [...], "Abuse detection": [...], "Which SOP?": [...], "Knowledge-gap demos": [...], "Guardrail demos": [...]}` (4 each).
- `GET  /api/qc` → human QC audit: `{sample_rate, eligible, sampled, pending, correct, incorrect, accuracy: number|null, by_verdict: {verdict: {correct, incorrect, accuracy}}, auto_flagged, auto_checked, sop_incorrect: {sop_id: n}, queue: QCRow[], reviewed: QCRow[]}`. Systematic sampling: every `QC_SAMPLE_EVERY`-th (default 5 = 20%) fresh answered / needs_human question. `QCRow` = `{id, text, investigator, case_id, created_at, category, status, confidence, citations, answer, action_plan, qc, sampled_at}` (+ `verdict, reviewer, note, reviewed_at` once reviewed).
- `POST /api/qc/{question_id}` body `{verdict: "correct"|"incorrect", reviewer, note?}` → `{record, summary}`. 404 if not in the queue, 409 if already reviewed. `incorrect` increments `qc_incorrect` on each cited SOP and, for SME-learned SOPs, counts as an unhelpful vote in that gap's post-resolution monitoring. Simulator auto-reviews ~70% of sampled questions (mostly correct).
- `GET  /api/analysis` → `{summary, top_topics, top_questions, gap_questions, owners, verification, feedback, qc}` (`qc` = the /api/qc summary without queue/reviewed lists):
  - `summary`: `{questions, distinct_questions, gap_questions, open_gaps, overdue_gaps, avg_time_to_resolve_hours, helpful_rate, filled, verified, pct_verified, reopen_rate}`
  - `top_topics[]` (≤10, by count): `{id, label, count, category, answered_rate, gap_rate, avg_confidence, top_sop: {id,title,count}|null, sample_questions[3], is_gap, gap_cluster_id, gap_status, owner: {name,team}|null}` — all non-blocked questions clustered by TF-IDF similarity
  - `top_questions[]` (≤10): `{text, count, category, latest_status, last_asked, answered_rate, gap_rate, avg_confidence, top_sop}`
  - `gap_questions[]`: `{id, text, investigator, case_id, created_at, category, status, confidence, cluster_id, cluster_label, cluster_status, owner, owner_team, overdue}`
  - `owners[]`: `{name, team, backup, sla_hours, clusters, open, escalated, pending_review, resolved, reopened, overdue, waiting_questions, est_hours_saved, avg_time_to_resolve_hours, on_time_rate}`
  - `verification[]`: `{cluster_id, label, cluster_status, owner, owner_team, resolved_by, reviewer, article_id, status, score, checks, time_to_resolve_hours, reopened_count, coverage, probes, monitoring, conflicts}`
  - `feedback`: `{helpful, unhelpful, rated_questions, helpful_rate, by_category: {cat: {helpful, unhelpful, helpful_rate}}}`
  - UI refetches it (throttled ~3s) on `question_done` / `gap_updated` / `kb_updated`.
- `GET  /api/kb` → `KBArticle[]`
- `GET  /api/evals` → `EvalSummary`
- `POST /api/simulator/start` body `{interval_sec?: number}` (default 3) ; `POST /api/simulator/stop` ; `GET /api/simulator/status` → `{running:boolean, interval_sec:number, generated:number}`
- `POST /api/reset` → reseed everything
- `GET  /api/stream` → Server-Sent Events. Each event: `event: <type>\ndata: <json>\n\n`
  - `question_received` → Question (status processing)
  - `agent_step` → `{question_id, step: AgentStep}`
  - `question_done` → Question (with `action_plan` + `qc`)
  - `gap_updated` → GapCluster
  - `kb_updated` → KBArticle
  - `evals` → EvalSummary
  - `qc_updated` → QC summary (no lists) when a question is sampled or reviewed
  - keepalive comment every 15s
- Simulator also posts feedback on ~35% of answered questions (mostly helpful).
- Owner routing (`data/owners.json`): keyword overrides (most hits wins) beat category defaults. SLA clock speed: env `DEMO_CLOCK_SPEEDUP` (default 60 → 1 real minute = 1 SLA hour).
- Verification checks: (1) guardrail scan of SME text (PII redacted; injection/blanket → article quarantined), (2) policy conflict vs closest verified SOPs (much harsher first-offense action → fail), (3) re-answer test (≥67% of waiting questions answered citing the article, confidence up), (4) 3 held-out paraphrase probes, dry-run, against an index without the trigger questions/title (≥2 must cite the article), (5) two-person peer review, (6) post-resolution monitoring (≥2 later gaps matching the cluster, or ≥2 👎 on answers citing the article that are ≥40% of its votes → auto `reopened`; env REOPEN_REGAPS, REOPEN_UNHELPFUL, REOPEN_UNHELPFUL_RATE). Answers citing a provisional article are prefixed `[Provisional SOP — pending peer review]`.
- Simulator auto-starts on boot (env `SIM_AUTOSTART=1` default) so the demo looks live immediately. Add small artificial delay (~150-400ms) per agent step so the UI can animate the trace.

## Render
Single docker web service, port from `$PORT`, health check `/api/health`, free plan. Frontend calls relative `/api/...` (dev: Vite proxy to localhost:8000).
