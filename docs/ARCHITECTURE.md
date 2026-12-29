# Architecture: Knowledge Gap Agent

The Knowledge Gap Agent is a small **multi-agent RAG system that keeps learning**. Investigators (trust & safety and fraud) ask questions in the middle of an investigation. The system answers right away from the SOP knowledge base when it can. When it can't, it records a **knowledge gap**, groups repeat questions together, sends the group to a subject-matter expert (SME) along with a drafted SOP, and adds the SME's answer to the knowledge base. After that, the same question gets answered automatically.

![System architecture](./architecture.svg)

---

## 1. System architecture

```mermaid
flowchart LR
    subgraph UI["Investigator UI (React + TypeScript)"]
        Feed["Live question feed"]
        Trace["Agent trace viewer"]
        GapsUI["Gap clusters + SME console"]
        KBUI["Knowledge base"]
        EvalUI["Evals dashboard"]
        AnUI["Analysis tab<br/>(topics, gaps, owners, verification, QC audit)"]
        CopUI["Copilot chat<br/>(Action Verdict)"]
        ArchUI["Architecture & Goal tab"]
    end

    Sim["Simulator<br/>(fake investigator questions)"]

    subgraph API["FastAPI service"]
        REST["REST /api/*"]
        SSE["SSE /api/stream<br/>(event bus)"]
        CHAT["POST /api/chat<br/>(help / answer)"]
        QCAPI["/api/qc<br/>(QC audit)"]
    end

    subgraph Agents["Multi-agent pipeline"]
        Orch{{"Orchestrator"}}
        A1["1 Intake"]
        A2["2 Classifier"]
        A3["3 Retriever"]
        A4["4 Drafter"]
        A5["5 Guardrail"]
        A6["6 Evaluator"]
        A7["7 Gap Detector"]
        A8["8 Curator"]
        AP["9 Action Planner<br/>(Action Verdict + QC)"]
        A9["Verifier<br/>(on resolve)"]
        BB[("Shared blackboard<br/>(question context + trace)")]
    end

    subgraph Stores["State"]
        KB[("SOP knowledge base")]
        IDX[("TF-IDF index")]
        GAP[("Gap store<br/>(clusters)")]
        EV[("Eval store<br/>(metrics)")]
    end

    GR["Guardrails layer<br/>PII, injection, irreversible-action,<br/>citation, harmful content"]
    LLM["Claude LLM (optional)<br/>ANTHROPIC_API_KEY"]
    SME(("SME / Policy owner"))

    UI -- "POST question / resolve gap" --> REST
    SSE -- "question_received, agent_step,<br/>question_done, gap_updated,<br/>kb_updated, evals" --> UI
    Sim --> REST
    REST --> Orch
    Orch --> A1 --> A2 --> A3 --> A4 --> A5 --> A6 --> A7
    A7 -- "cluster >= 3" --> A8
    A8 --> AP
    CopUI -- "message" --> CHAT --> Orch
    AP -- "~20% sample" --> QCAPI
    QCAPI -- "incorrect → SOP counter + monitoring" --> GAP
    A1 & A2 & A3 & A4 & A5 & A6 & A7 & A8 <--> BB
    Orch -- publish --> SSE
    A3 <--> IDX
    IDX <--> KB
    A4 -. "if key set" .-> LLM
    A1 & A5 --- GR
    A6 --> EV
    A7 --> GAP
    A8 --> GAP
    A8 -- "ingest + re-index" --> KB
    GAP -- "escalation + drafted SOP<br/>routed to owner (SLA)" --> SME
    SME -- "answer" --> GapsUI
    A8 -- "provisional article" --> A9
    A9 -- "6 checks + score" --> GAP
    Peer(("Peer reviewer")) -- "approve / reject" --> GapsUI
    REST -- "GET /api/analysis" --> AnUI
```

**Key design choices**

| Choice | Why |
|---|---|
| Fixed agent pipeline with an orchestrator and a shared blackboard | Easy to explain in a demo and easy to debug. Every agent reads and writes one context object, and each agent's work is saved as an `AgentStep` in the trace. |
| TF-IDF retrieval (no vector DB) | No setup and no API key, and it gives the same results every run. That's enough for a KB of about 100 articles. Roadmap: swap in embeddings and a vector DB. |
| SSE instead of WebSockets | One-way server-to-UI streaming over plain HTTP. Works on Render's free plan with no extra setup. |
| Optional LLM | If `ANTHROPIC_API_KEY` isn't set, the Drafter builds answers from templates and retrieved text. The demo never depends on network access. |
| Single Docker service | The FastAPI app serves both `/api/*` and the built SPA from `backend/static`. That means one Render web service and no CORS. |

---

## 2. One question through the agents (sequence)

```mermaid
sequenceDiagram
    autonumber
    actor Inv as Investigator
    participant UI as React UI
    participant API as FastAPI
    participant O as Orchestrator
    participant In as Intake
    participant Cl as Classifier
    participant Re as Retriever
    participant Dr as Drafter
    participant Gu as Guardrail
    participant Ev as Evaluator
    participant Gd as Gap Detector
    participant Cu as Curator
    participant AP as Action Planner
    participant Bus as SSE bus

    Inv->>UI: "Warn vs suspend for first-time counterfeit listing?"
    UI->>API: POST /api/questions
    API->>O: run(question)
    O-->>Bus: question_received (status=processing)
    O->>In: normalize, extract entities, redact PII
    In-->>O: clean text + entities
    O-->>Bus: agent_step(Intake)
    O->>Cl: classify
    Cl-->>O: category=enforcement_action, urgency=high
    O-->>Bus: agent_step(Classifier)
    O->>Re: top-k over TF-IDF index
    Re-->>O: SOP-ENF-003 (0.62), SOP-ENF-001 (0.41)
    O-->>Bus: agent_step(Retriever)
    O->>Dr: draft answer with citations
    Dr-->>O: answer + confidence 0.81
    O-->>Bus: agent_step(Drafter)
    O->>Gu: check PII, citations, irreversible action, injection
    alt suspend/ban recommended and confidence < 0.75
        Gu-->>O: needs_human
    else harmful or injection
        Gu-->>O: block
    else
        Gu-->>O: pass
    end
    O-->>Bus: agent_step(Guardrail)
    O->>Ev: score groundedness, relevance, citation, guardrail
    Ev-->>O: overall 0.84
    O-->>Bus: agent_step(Evaluator) + evals
    O->>Gd: confidence < 0.55 or needs_human?
    alt knowledge gap
        Gd-->>O: added to cluster GC-7 (count=3, escalated)
        O-->>Bus: gap_updated
        O->>Cu: draft proposed SOP for GC-7
        Cu-->>O: proposed_sop
        O-->>Bus: gap_updated (proposed_sop)
    else answered
        Gd-->>O: no gap
    end
    O->>AP: build Action Verdict + run 6 QC checks
    AP-->>O: action_plan (e.g. REMOVE LISTING + WARN SELLER), qc PASS
    O-->>Bus: agent_step(ActionPlanner)
    O-->>Bus: qc_updated (if sampled for human QC)
    O-->>Bus: question_done
    Bus-->>UI: stream events (trace animates live)
```

---

## 3. Continuous-learning loop

```mermaid
flowchart TD
    Q["Investigator question"] --> P["Pipeline: Intake → Classifier →<br/>Retriever → Drafter → Guardrail → Evaluator"]
    P --> C{"confidence ≥ 0.55<br/>and guardrail ≠ needs_human?"}
    C -- yes --> ANS["Answered instantly<br/>(with SOP citations)"]
    C -- no --> GAP["Gap Detector: log knowledge gap"]
    GAP --> CL{"Similar to an existing cluster?<br/>(cosine ≥ 0.35)"}
    CL -- yes --> ADD["Add to cluster, count++"]
    CL -- no --> NEW["Create new cluster (open)"]
    ADD --> TH{"count ≥ 3?"}
    NEW --> TH
    TH -- no --> WAIT["Stay open<br/>(est. hours lost = count × 4h)"]
    TH -- yes --> ESC["Status = escalated"]
    NEW --> OWN["Route to owner (owners.json)<br/>keyword rule or category default; SLA starts"]
    ESC --> CUR["Curator drafts proposed SOP<br/>from sample questions + nearest articles"]
    CUR --> SME["Gap owner (SME) reviews in UI<br/>and resolves with an answer"]
    SME --> ING["Curator ingests article into KB<br/>(source = sme_learned, status = provisional)"]
    ING --> RE["Re-index TF-IDF"]
    RE --> REANS["Re-answer pending questions in cluster<br/>status = pending_review"]
    REANS --> VER["Verifier agent: guardrail scan, policy conflict check,<br/>re-answer test, held-out paraphrase probes"]
    VER --> PEER{"Peer reviewer<br/>(not the resolver) approves?"}
    PEER -- approve --> OK["Article verified, gap resolved"]
    PEER -- reject --> REJ["Article withdrawn from retrieval<br/>gap reopened, fresh SLA"]
    REJ --> SME
    OK --> AUTO["Future similar questions<br/>auto-answered"]
    AUTO --> MON["Monitoring: later matching questions<br/>+ investigator feedback + QC audits"]
    MON -- "≥2 new gaps, or ≥2 unhelpful (≥40% of votes)" --> REOPEN["Auto-reopen gap"]
    REOPEN --> SME
    AUTO -.-> Q
```

---

## 4. Agents

| # | Agent | Responsibility | Inputs | Outputs | Guardrail / eval hooks |
|---|---|---|---|---|---|
| 1 | **IntakeAgent** | Clean up the text, pull out entities (action words, policy area), redact PII | Raw question text | Clean text, entities, redaction count | PII redaction (emails, phones, card-like numbers) before anything else sees the text. Injection pre-scan. |
| 2 | **ClassifierAgent** | Assign category and urgency | Clean text, entities | `category` (6-value enum), `urgency` low/med/high | Per-category metrics in `EvalSummary.by_category` |
| 3 | **RetrieverAgent** | RAG over the SOP KB with TF-IDF | Clean text, category | Top-k articles with scores | Low top score lowers Drafter confidence. Relevance eval uses these scores. |
| 4 | **DrafterAgent** | Write an answer that cites SOP ids, and compute confidence | Question, top-k articles | Answer, citations, confidence | Uses Claude only if a key is set, with a template fallback otherwise. Citations are required. |
| 5 | **GuardrailAgent** | Safety and policy checks | Draft, confidence, citations | Verdict `pass` / `block` / `needs_human` with reasons | PII leak, missing citation, irreversible action (suspend/ban) with confidence < 0.75, harmful or out-of-policy content, prompt injection |
| 6 | **EvaluatorAgent** | Online eval of every answer | Draft, citations, guardrail verdict | groundedness, relevance, citation_present, guardrail_pass, overall | Feeds the eval store and the `evals` SSE event. The offline golden set runs in CI. |
| 7 | **GapDetectorAgent** | Find and cluster knowledge gaps | Confidence, verdict, question vector | Gap cluster id; escalation when count ≥ 3 | Gap rate, needs-human rate, and est. hours saved metrics |
| 8 | **CuratorAgent** | Draft an SOP for escalated clusters and ingest SME answers | Escalated cluster, SME answer | Proposed SOP, new KB article, re-answered questions | Human in the loop: nothing is added to the KB without SME approval |
| 9 | **ActionPlannerAgent** | Turn the result into the Action Verdict and run automated QC (`app/action_planner.py`, `app/qc.py`) | Final status, recommended action, cited SOP text, guardrail reasons, gap cluster owner + SLA | `action_plan` {verdict, headline, severity, steps, dont, rationale, sop_refs, owner?, sla_due?, interim?}, `qc` {status, checks[6]} | QC: grounded ≥ 0.6, cited, guardrails enforced, confidence threshold, human-review rule, PII redacted. Orchestrator samples ~20% into the human QC queue. |
| + | **VerifierAgent** | Check that a filled gap is correct (runs on `POST /api/gaps/{id}/resolve`, not per question) | SME answer, new provisional article, cluster's waiting questions | `verification` {status, score, checks[]} on the cluster; Verifier steps in the resolve trace and on re-answered questions | Guardrail scan, policy conflict check, re-answer test, held-out paraphrase probes (dry-run, no side effects), two-person peer review (`POST /api/gaps/{id}/review`), post-resolution monitoring + feedback |
| - | **Orchestrator** | Run the pipeline, time each step, publish events | Question | Final `Question` with full `trace` | Catches errors from any agent and marks that step `warn`/`blocked` |

## 5. Guardrails (defense in depth)

1. **Input:** PII redaction and prompt-injection detection (patterns like "ignore previous instructions" or "system prompt").
2. **Grounding:** an answer with no SOP citation can never be marked `answered`.
3. **Irreversible actions:** recommending suspend or ban with confidence < 0.75 always goes to human review.
4. **Content:** harmful or out-of-policy requests (for example, doxxing a seller) are blocked.
5. **Output:** a PII leak check runs on the final answer.
6. **Learning gate:** KB writes happen only after the gap owner resolves a cluster; the article stays *provisional* (and labelled in answers) until a different person approves it; SME text with injection/blanket-enforcement is quarantined.
7. **After go-live:** post-resolution monitoring and investigator feedback auto-reopen a filled gap that is not working.

## 5a. Ownership, SLA & the Analysis tab

- `app/owners.py` + `app/data/owners.json`: every new gap cluster is routed to an owner (keyword rule, else category default) with a backup and an SLA; `overdue` and `sla_remaining_hours` are computed fields on `GapCluster`. `app/clock.py` runs the SLA clock 60× faster in the demo (`DEMO_CLOCK_SPEEDUP`).
- `app/verification.py`: the six checks, scoring and monitoring/reopen logic used by the VerifierAgent.
- `app/analysis.py` → `GET /api/analysis`: top topics (TF-IDF clustering of all questions), top exact questions, gap questions, owner scorecards, verification cards and feedback. The UI refetches it (throttled to one request per 3 s) on `question_done`, `gap_updated` and `kb_updated` events.

## 5b. Copilot, Action Verdict & QC

- `app/chat.py` → `POST /api/chat`: regex intent (help / smalltalk / answer). Help and smalltalk never run the pipeline. Answers call `Orchestrator.ask(..., investigator="You (Copilot)")`, so they appear in the live feed and stream `agent_step` events that the Copilot uses to animate the agents working. One case id per `session_id`.
- `app/action_planner.py`: deterministic verdict mapping (blocked → `REQUEST BLOCKED`; gap → `HOLD — NO SOP YET` with owner, SLA and interim guidance; needs_human → `<ACTION> — LEAD SIGN-OFF REQUIRED`; answered → from the Drafter's recommended action). Steps are the most question-relevant directive sentences of the cited SOP, then per-verdict templates and a case-log step.
- `app/qc.py`: 6 automated checks per answer and the `QCAudit` queue on the store (systematic every-5th sampling, `GET/POST /api/qc`). An incorrect audit increments `KBArticle.qc_incorrect` and calls `verification.record_feedback(..., helpful=False)` so learned SOPs are monitored. `qc_updated` SSE events keep the Analysis tab live.

## 6. Evals

- **Online (every answer):** groundedness (share of answer terms covered by the cited articles), relevance (retrieval score), citation present, guardrail pass, and an overall weighted score. These are combined into `EvalSummary` and streamed live.
- **Automated QC (every answer)** and a **human QC audit** (~20% sample) — see §5b.
- **Offline (CI):** `python -m app.evals_runner` runs a golden set of labelled questions (expected category, expected citation, expected guardrail verdict) with `AGENT_DELAY_MS=0`. The run fails if accuracy drops below threshold.

## 7. Deployment

```mermaid
flowchart LR
    Dev["git push main"] --> GH["GitHub"]
    GH -- "CI: pytest, evals, tsc, build" --> GH
    GH -- "autoDeploy (render.yaml)" --> R["Render web service (Docker, free)"]
    subgraph Image["Docker image"]
        N["Stage 1: node:20-alpine<br/>npm run build"] --> Py["Stage 2: python:3.11-slim<br/>uvicorn app.main:app<br/>+ backend/static (SPA)"]
    end
    R --> Image
    R -- "health: /api/health" --> R
```
