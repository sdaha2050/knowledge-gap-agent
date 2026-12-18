# PRD — Knowledge Gap Agent

| | |
|---|---|
| **Author** | Saurabh (Product Owner) |
| **Status** | Draft v1 — demo / MVP |
| **Date** | Dec 18, 2026 |
| **Stack** | Python multi-agent backend (FastAPI) · TypeScript/React frontend · Render |

---

## 1. Problem

Trust & Safety and fraud investigators make enforcement decisions all day: warn or suspend, abusive or not, which SOP applies. When they're unsure, they open a SIM ticket to a policy SME and wait, often **4+ hours**, while the case sits idle.

Three things make this expensive:

| Pain | Impact |
|---|---|
| **Same questions keep coming back.** Different investigators ask the same thing in different words. | SMEs answer the same question many times. The answer never makes it into an SOP. |
| **There's no signal for where the SOPs fall short.** Questions live in tickets, Slack, and DMs. | Policy owners can't see which gaps cost the most. |
| **Decisions drift.** One investigator warns where another suspends. | Enforcement is uneven, appeals overturn decisions, and it's a regulatory risk. |

## 2. Goal

Give investigators an **instant, grounded answer** from the SOP knowledge base. When there is no good answer, **detect the gap, group repeat questions together, escalate the gap to the right SME with a drafted SOP fix, and learn the SME's answer** so the question never has to be asked again.

### Non-goals (MVP)
- Taking enforcement actions on its own (it advises; a human decides).
- Replacing SMEs or policy owners.
- Production integrations (SIM/Jira, case tools, SSO). These are mocked in the demo.

## 3. Users & personas

| Persona | Need | How the product serves them |
|---|---|---|
| **Investigator** | A fast, defensible answer mid-case | Answer in seconds, with a confidence score and cited SOP |
| **Policy SME / SOP owner** | Fewer repeat tickets, and knowing which SOP gaps matter most | A gap board ranked by volume and hours lost, with a drafted SOP to approve |
| **T&S program / ops leader** | Consistency, throughput, audit trail | KPIs, a trace for every answer, eval metrics |

## 4. User stories

1. As an investigator, I ask "warn or suspend for a first-time counterfeit listing?" and get the action plus the SOP ID in under 5 seconds.
2. As an investigator, if the system isn't sure, it tells me so. It sends the question to a human instead of guessing.
3. As an SME, I see that "AI-generated product images" was asked 5 times this week. I get a drafted SOP section that I can edit and approve in one click.
4. As an SME, once I approve, every pending question on that topic gets answered automatically.
5. As an ops leader, I can see auto-answer rate, groundedness, guardrail blocks, and hours saved.

## 5. Solution — the multi-agent design

Eight specialist agents work in a pipeline. They share a **blackboard** (context object) that each agent reads from and writes to, and an orchestrator coordinates them.

| # | Agent | Responsibility | Output |
|---|---|---|---|
| 1 | **Intake** | Normalize the question, extract entities, redact PII | Clean question + entities |
| 2 | **Classifier** | Assign a category (enforcement action, abuse detection, SOP lookup, evidence threshold, escalation path, policy ambiguity) and urgency | Category, urgency |
| 3 | **Retriever** | Search the SOP KB (TF-IDF RAG; vector DB on the roadmap) | Top-k SOPs with scores |
| 4 | **Drafter** | Write an answer that cites SOP IDs (Claude if a key is set, otherwise templates) | Answer + confidence |
| 5 | **Guardrail** | Enforce safety rules (§6) | pass / needs_human / block |
| 6 | **Evaluator** | Score the answer (groundedness, relevance, citation, safety) | Eval scores |
| 7 | **Gap Detector** | Log low-confidence questions as gaps and group similar ones | Gap cluster |
| 8 | **Curator** | When a cluster hits 3, escalate it and draft an SOP. When the SME resolves it, add the answer to the KB, re-index, and re-answer pending questions | Proposed SOP, new KB article |

**Continuous learning loop:** gap → cluster → escalate (≥3) → Curator drafts SOP → SME approves/edits → added to KB → re-index → automatic answers from then on.

## 6. Guardrails (handling mishaps)

| Rule | Trigger | Action |
|---|---|---|
| PII protection | Email, phone, card number in the question | Redact before processing; never echo back |
| Citation required | Answer has no SOP citation | Downgrade to needs_human |
| Irreversible action threshold | Recommends suspend/ban/terminate with confidence < 0.75 | needs_human (human-in-the-loop) |
| Prompt injection | "Ignore previous instructions…", attempts to override policy | Block + log |
| Blanket or discriminatory enforcement | "Ban everyone from region X" | Block + log |
| Low confidence | Confidence < 0.55 | Don't guess; log a knowledge gap |

## 7. Evals

- **Online (every answer):** groundedness (how much of the answer the cited SOPs support), relevance, citation present, guardrail pass, overall score. These feed the live dashboard.
- **Offline (CI gate):** a golden set of labeled questions (expected category, expected SOP, expected guardrail verdict). The build fails if the pass rate is below **80%**.
- **Roadmap:** LLM-as-judge, SME thumbs up/down feedback, drift monitoring by category.

## 8. Success metrics

| Metric | MVP target |
|---|---|
| Auto-answer rate (covered topics) | ≥ 70% |
| Median time to answer | < 5 sec (vs ~4 hrs SIM) |
| Groundedness (avg) | ≥ 0.8 |
| Unsafe irreversible recommendations reaching the investigator | 0 |
| Repeat SIM tickets on resolved gaps | −50% within 1 quarter |
| SME hours saved / week | Tracked (count × 4 hrs) |

## 9. Functional requirements (MVP)

- Live feed of investigator questions (simulated stream + manual "Ask").
- Agent trace view for each question (step, status, latency).
- Gap board: clusters, counts, status, proposed SOP, SME "Resolve" action.
- Knowledge base view (seed vs SME-learned articles).
- KPI and eval dashboard.
- Real-time updates over Server-Sent Events.
- Works offline with no API key; Claude is optional.
- Deploys with one click to Render (Docker, free tier).

## 10. Non-functional requirements

- Explainability: every answer shows its citations and the full agent trace.
- Auditability: every guardrail decision is logged with reasons.
- Latency: < 5 s end-to-end with no LLM.
- Privacy: PII is redacted at intake, before retrieval or any LLM call.

## 11. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Wrong advice leads to a wrong enforcement action | Human-in-the-loop for irreversible actions; confidence thresholds; citations |
| A bad SME answer gets added to the KB | SME approval required; source tagged `sme_learned`; versioning on roadmap |
| Over-clustering unrelated questions | Similarity threshold tuning; SME can split clusters (roadmap) |
| Investigators over-trust the tool | Confidence shown on every answer; "advisory only" wording |

## 12. Roadmap

| Phase | Scope |
|---|---|
| **MVP (this demo)** | 8 agents, TF-IDF RAG, guardrails, evals, gap clustering, SME learning loop, Render deploy |
| **V1** | Vector DB (pgvector), real SIM/Jira intake, Slack bot, RBAC/SSO, persistent store |
| **V2** | LLM-as-judge evals, SOP versioning and diffs, multilingual, gap-priority scoring by enforcement impact |
| **V3** | Proactive SOP refresh from policy changes, cross-team knowledge sharing |

## 13. Open questions

1. Who owns final approval of SME-learned SOPs: the SME alone or a policy review board?
2. What escalation threshold (3) and similarity threshold (0.35) should production use? Tune them on real ticket history.
3. How long should question logs be kept, given privacy requirements?
