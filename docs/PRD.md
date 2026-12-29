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
6. As a T&S leader, I open the **Analysis** tab and see the top asked topics, every open knowledge-gap question, the named owner of each gap and whether they are inside their SLA.
7. As a policy owner, I resolve a gap, and a **second person** must approve my answer before it is marked verified.
8. As a T&S leader, I can see **why** we trust each filled gap: six checks with pass/fail details, plus live investigator feedback after go-live.

## 5. Solution — the multi-agent design

Nine specialist agents work in a pipeline. They share a **blackboard** (context object) that each agent reads from and writes to, and an orchestrator coordinates them.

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
| 9 | **Action Planner** | Turn the result into an **Action Verdict** (verdict, steps, don'ts, rationale, SOP refs; owner + SLA for gaps) and run automated QC (§6b) | `action_plan`, `qc` |

A tenth agent, the **Verifier**, runs when a gap owner fills a gap (see §6a).

**Continuous learning loop:** gap → cluster → **route to owner (SLA starts)** → escalate (≥3) → Curator drafts SOP → owner answers → added to KB as *provisional* → re-index → **Verifier runs 5 automated checks** → **peer approves (two-person rule)** → verified → monitoring + investigator feedback keep checking (auto-reopen on failure).

## 6. Guardrails (handling mishaps)

| Rule | Trigger | Action |
|---|---|---|
| PII protection | Email, phone, card number in the question | Redact before processing; never echo back |
| Citation required | Answer has no SOP citation | Downgrade to needs_human |
| Irreversible action threshold | Recommends suspend/ban/terminate with confidence < 0.75 | needs_human (human-in-the-loop) |
| Prompt injection | "Ignore previous instructions…", attempts to override policy | Block + log |
| Blanket or discriminatory enforcement | "Ban everyone from region X" | Block + log |
| Low confidence | Confidence < 0.55 | Don't guess; log a knowledge gap |

## 6a. Analysis, ownership & verification of filled gaps

The Analysis tab answers four questions a T&S leader asks.

| Question | How the product answers it |
|---|---|
| What do investigators ask most? | All questions are clustered by similarity into **topics** (count, answered %, avg confidence, most-cited SOP, gap badge). Exact repeated questions are ranked too. |
| Which questions are knowledge gaps? | A table of every question still in `gap` / `needs_human`, with investigator, case, confidence, gap cluster, owner and status. Filter by status, owner, overdue. |
| Who owns each gap, and are they on time? | **Owner routing:** keyword rules first (e.g. "VAT" → Tax Compliance Policy, "gift card" → Payments Risk, "AI-generated" → Content Integrity), else the category's default owner. Every owner has a **backup** (default peer reviewer) and an **SLA**. Owner cards show to-answer / reopened / in review / verified, overdue, avg time to answer and on-time rate. |
| How do we know a filled gap is correct? | The **Verifier agent** + a human peer run six checks (below) and produce a score and status per filled gap. |

**Owner directory & SLA.** `backend/app/data/owners.json` maps policy areas to (fictional) owners. The SLA clock starts when the cluster is created. In the demo the clock runs 60× faster (`DEMO_CLOCK_SPEEDUP`, 1 real minute = 1 SLA hour) so an unanswered gap visibly goes **overdue** during a 10-minute walkthrough. A reopened gap gets a fresh SLA for the same owner.

**The six verification checks**

| # | Check | Pass when | Failure handling |
|---|---|---|---|
| 1 | Guardrail scan | SME text has no PII, no prompt-injection text, no blanket/discriminatory enforcement | PII is redacted; injection/blanket text = article **quarantined** (not retrievable) and approval is blocked |
| 2 | Policy conflict check | SME text does not recommend a much harsher action than the closest existing SOP for the same situation (e.g. "ban on first offense" vs SOP "warn on first offense") | Fails naming the conflicting SOP id; status `at_risk` |
| 3 | Re-answer test | ≥ 67% of the questions waiting on the gap are now answered citing the new article, and avg confidence goes up | Status `at_risk` |
| 4 | Held-out paraphrase probes | 3 reworded questions (Claude if a key is set, templates otherwise) run with **no side effects** against an index where the original questions and the cluster title are held out; ≥ 2 must be answered citing the new article from the SME's words alone | Catches vague answers ("ask your manager") that only "work" because the trigger questions were indexed |
| 5 | Two-person peer review | A second person (not the resolver) approves. Until then the article is `provisional` and answers citing it are labelled "[Provisional SOP — pending peer review]" | Reject → article withdrawn from retrieval, answers that used it are re-run, gap **reopened** for the same owner |
| 6 | Post-resolution monitoring | Later matching questions are answered and investigators rate the answers helpful | ≥ 2 new gaps on the topic, or ≥ 2 unhelpful votes (thumbs down or incorrect QC audits) on answers citing the article that are ≥ 40% of its votes (so one stray vote among many helpful ones does not reopen a good SOP) → gap **auto-reopened** |

Score = passed checks / 6. Status: **verified** (peer-approved and all automated checks pass), **pending_review**, **at_risk** (an automated check failed), **failed** (peer rejected), **reopened** (monitoring).

**Investigator feedback.** Every answered question has thumbs up / down under its Action Verdict (`POST /api/questions/{id}/feedback`). The simulator rates ~35% of answers so the signal is visible in the demo.

**New metrics**

| Metric | Definition | Target (pilot) |
|---|---|---|
| Time to resolve a gap | Owner assignment → SME answer (SLA hours) | Inside owner SLA for ≥ 90% of gaps |
| On-time rate | Gaps answered within SLA / gaps answered | ≥ 90% |
| Overdue gaps | Unanswered gaps past SLA | 0 older than 2× SLA |
| % filled gaps verified | Filled gaps passing all 6 checks / filled gaps | ≥ 80% |
| Reopen rate | Filled gaps reopened (peer reject or monitoring) / filled gaps | ≤ 10% |
| Helpful rate | helpful / (helpful + unhelpful) votes on answers | ≥ 85% overall, tracked per category |

## 6b. Copilot chat & the Action Verdict

**Problem it solves:** a cited paragraph still leaves the investigator to work out the action. The brief: *whenever we answer, the investigator must know what action to take.*

- **Copilot** (`POST /api/chat`) replaces the old Ask box. Greetings and "what can you do" get a help message and sample questions without running the pipeline; any case question runs the full pipeline. One case id per conversation; 3 contextual follow-up suggestions per answer. Sample questions are grouped (`GET /api/chat/samples`): enforcement decisions, abuse detection, which SOP, knowledge-gap demos, guardrail demos. ⌘K / Ctrl+K opens it from anywhere.
- **Action Verdict** on every answer (Copilot, trace panel, feed): verdict bar (semantic color + icon + mono-caps headline such as `WARN SELLER`, `SUSPEND — LEAD SIGN-OFF REQUIRED`, `ESCALATE TO LEGAL`, `HOLD — NO SOP YET`, `REQUEST BLOCKED`; severity; confidence; SOP pills) → **Do this now** (3-5 steps; directive sentences from the cited SOP first) → **Don't** (1-2 lines) → **Why** (1-2 sentences with SOP ids) → **QC stamp** → follow-ups + feedback.
- **Gaps** get interim guidance (hold irreversible actions, preserve evidence, case attached to the gap, owner + SLA). **Blocked** requests explain why and how to rephrase. **Needs-human** answers say who signs off.
- Built deterministically by `app/action_planner.py`, so it works offline and is testable.

## 6c. QC audit (automated + human)

| Layer | How | Output |
|---|---|---|
| Automated QC (every answer) | 6 checks: grounded (≥ 0.6), cited, guardrails enforced, confidence threshold respected (abstain < 0.55), human-review rule (irreversible < 0.75 routed), PII redacted | PASS / FLAGGED stamp on the Action Verdict |
| Human QC audit (T&S QA practice) | Systematic sample of ~20% (every 5th) answered / needs-human questions into a QA queue; reviewer marks correct / incorrect | QC accuracy overall and by verdict |
| Closing the loop | Incorrect → `qc_incorrect` count on each cited SOP; for SME-learned SOPs it counts as an unhelpful vote in monitoring (can reopen the gap) | SOPs that produce wrong actions surface quickly |

**QC metrics**

| Metric | Definition | Target (pilot) |
|---|---|---|
| QC accuracy | correct / (correct + incorrect) human audits | ≥ 95% overall; ≥ 98% on irreversible verdicts |
| QC sample rate | sampled / eligible answered + needs-human questions | 20% (tunable via `QC_SAMPLE_EVERY`) |
| Auto-QC flag rate | answers with any failed automated check / answers | ≤ 2% |

## 7. Evals

- **Online (every answer):** groundedness (how much of the answer the cited SOPs support), relevance, citation present, guardrail pass, overall score. These feed the live dashboard.
- **Offline (CI gate):** a golden set of labeled questions (expected category, expected SOP, expected guardrail verdict). The build fails if the pass rate is below **80%**.
- **Filled-gap verification:** six checks per SME answer (§6a), including held-out paraphrase probes and post-resolution monitoring.
- **Human signal:** investigator thumbs up / down per answer, rolled up into a helpful rate per category; human QC audit accuracy (§6c).
- **Roadmap:** LLM-as-judge, drift monitoring by category.

## 8. Success metrics

| Metric | MVP target |
|---|---|
| Auto-answer rate (covered topics) | ≥ 70% |
| Median time to answer | < 5 sec (vs ~4 hrs SIM) |
| Groundedness (avg) | ≥ 0.8 |
| Unsafe irreversible recommendations reaching the investigator | 0 |
| Answers with an explicit action (Action Verdict) | 100% |
| QC accuracy (human audit) | ≥ 95% |
| Repeat SIM tickets on resolved gaps | −50% within 1 quarter |
| SME hours saved / week | Tracked (count × 4 hrs) |

## 9. Functional requirements (MVP)

- Live feed of investigator questions (simulated stream) and a **Copilot** chat with sample questions.
- An **Action Verdict** on every answer, plus automated QC and a human QC audit queue.
- Agent trace view for each question (step, status, latency).
- Gap board: clusters, counts, status, proposed SOP, SME "Resolve" action.
- Knowledge base view (seed vs SME-learned articles; verified / provisional / rejected status and owner).
- Gap ownership: owner + backup + SLA countdown on every gap; peer review (approve/reject) on resolved gaps.
- Analysis tab: top topics, gap questions, owners & SLA, verification cards, investigator feedback.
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
| A bad SME answer gets added to the KB | Verifier agent (guardrail scan, policy conflict check, re-answer test, held-out probes), two-person peer review, provisional label until approved, monitoring + feedback auto-reopen |
| Gaps sit unanswered | Named owner per gap, SLA with overdue alerts, owner scorecards in Analysis |
| Over-clustering unrelated questions | Similarity threshold tuning; SME can split clusters (roadmap) |
| Investigators over-trust the tool | Confidence shown on every answer; "advisory only" wording |

## 12. Roadmap

| Phase | Scope |
|---|---|
| **MVP (this demo)** | 9 pipeline agents (incl. Action Planner) + Verifier, Copilot chat, Action Verdict, QC audit, TF-IDF RAG, guardrails, evals, gap clustering, owner routing + SLA, two-person review, SME learning loop, Analysis tab, Render deploy |
| **V1** | Vector DB (pgvector), real SIM/Jira intake, Slack bot, RBAC/SSO, persistent store |
| **V2** | LLM-as-judge evals, SOP versioning and diffs, multilingual, gap-priority scoring by enforcement impact |
| **V3** | Proactive SOP refresh from policy changes, cross-team knowledge sharing |

## 13. Open questions

1. Is a single peer reviewer enough for high-severity policy areas, or do some (legal, safety) need a review board?
2. What escalation threshold (3) and similarity threshold (0.35) should production use? Tune them on real ticket history.
3. How long should question logs be kept, given privacy requirements?
