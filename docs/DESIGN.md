# Design Spec — "Signal" redesign (v2)

Brief: Redesigning the Knowledge Gap Agent web app for Trust & Safety investigators, SMEs and T&S leaders (demo audience: hiring managers / stakeholders) on desktop web.
Goal: an investigator gets a clear, safe **action** in seconds. A leader sees gaps, owners, QC.
Tone: futuristic and premium, like a mission-control console, not a toy dashboard.
Main risk: looking like generic AI dashboard slop (violet, card soup, emoji). The other risk is answers that don't tell the investigator what to do.
Must remember: **the Action Verdict**. Every answer opens with one unmissable verdict block (WARN / SUSPEND / ESCALATE …), followed by numbered "do this now" steps and a QC stamp.
Constraints: existing React+TS (Vite, plain CSS) + FastAPI; offline-capable; Render free tier; keep all current features.
Research: the Refero MCP isn't connected in this environment, so these are bundled Refero craft references plus well-known product references (below).
Path: direct build with this reference lock (user asked to redesign and relaunch).

## References (synthesized, not copied)
| Source | Job it gets (bounded) |
|---|---|
| **Defense/ops-tech consoles (Palantir Gotham/Foundry, Anduril product UI)** — PRIMARY | Canvas, density, sharp geometry, mono data labels, "operator console" feel |
| **Linear (dark app UI)** | Sidebar app shell, keyboard-first command input, restrained hairline borders, crisp 13–14px UI type |
| **Vercel / Geist type system** | Typeface pairing (Geist Sans + Geist Mono), tabular numerals, tight tracking on display sizes |
| **Intercom Fin / modern support copilots** | Chat structure: suggested prompts, structured answer blocks, sources, follow-up chips |

## Reference lock
- **Primary direction:** operator console. Near-black graphite canvas, hairline grid, sharp 2–4px radius, mono uppercase micro-labels, dense but calm.
- **Preserve:** (1) graphite canvas `#07090C` with a subtle 1px grid texture; (2) sharp radius (≤4px on surfaces, 999px only on status pills); (3) mono uppercase labels with +0.08em tracking; (4) one signal accent; (5) a data-led image: the hero is a rendered knowledge-constellation bitmap, not CSS blobs.
- **Borrow only:** the Linear sidebar shell and ⌘K-style command input; Fin-style suggested-prompt chips and source pills.
- **Reject:** indigo/violet anywhere (the current purple gap color goes away); emoji icons (use lucide-react); decorative left accent stripes (a stripe only shows the semantic severity of an Action Verdict); card soup (use divided strips, tables and panels; cards only for clickable or interactive items); glassmorphism blobs; gradient text.

## Token commitments (roles are part of the token)
| Token | Value | Role (only use here) |
|---|---|---|
| `--bg` | `#07090C` | App canvas |
| `--surface-1` | `#0D1117` | Panels |
| `--surface-2` | `#131922` | Raised / hover / input |
| `--line` | `rgba(255,255,255,.07)` | Hairlines, grid |
| `--text-1/2/3` | `#E8EDF2` / `#9AA6B2` / `#5C6773` | Primary / secondary / muted |
| `--signal` | `#38F5C8` (signal mint) | **Live state + primary action only**: live dot, primary buttons, focus ring, active nav, "AI answered" mark. Never a background fill > 12% opacity |
| `--warn` | `#F5B83D` | Verdict WARN, SLA soon |
| `--danger` | `#FF5A4E` | Verdict SUSPEND/BAN, blocked, overdue |
| `--escalate` | `#5AA8FF` | Verdict ESCALATE / route to team |
| `--hold` | `#C7D0D9` on striped bg | Verdict HOLD (knowledge gap: no SOP yet) |
| `--ok` | `#4ADE80` | QC passed, verified |
| Radius | 2px controls, 4px panels, 999px pills | |
| Type | Geist Sans 400/500/600; Geist Mono 400/500 for labels, ids, numbers (tabular) | Display 32/40 −0.02em; H2 18/24; body 14/20; micro 11/14 mono uppercase +0.08em |
| Motion | 160ms ease-out for state; trace steps stagger 60ms; respects `prefers-reduced-motion` | |

## Media strategy
- **Hero / command header (Command Center):** a rendered bitmap, `docs`-quality. It's a "knowledge constellation": a 3D-projected point cloud of SOP knowledge (mint/white nodes with hairline edges), with 3–5 dark **voids** ringed in amber dashed circles. The voids are the knowledge gaps. Deep graphite background, subtle grain, no text. Rendered with Python + cairo at 2400×800 (3:1), exported WebP+PNG. It goes in `frontend/public/img/hero-constellation.webp`, `object-fit: cover`, with a gradient fade into the canvas.
- **Copilot empty state:** a square 1200×1200 crop/variant of the constellation, with one void highlighted ("ask anything; gaps get routed").
- **Agent pipeline:** lucide icons in 28px square tiles, connected by a hairline rail. These are code-native primitives, consistent with the console style.
- No stock photos of people or faces.

## Layout
- **App shell:** a 64px left rail (logo mark, nav icons with tooltips: Command Center, Copilot, Gaps, Analysis, Knowledge) and a top bar (title, environment pill "OFFLINE MODE" / "CLAUDE", live signal, simulator control, Reset, a ⌘K "Ask Copilot" command input).
- **Command Center:** hero band (constellation + headline + KPI strip divided by hairlines, mono tabular numbers), then a 3-column workspace: Live questions | Agent trace | Knowledge gaps.
- **Copilot (chatbot)** replaces the old Ask box. Conversation on the left (~62%); a context rail on the right with the current case, QC summary, suggested questions by category and recent gaps. The old Ask input in the feed becomes "Open in Copilot".
- **Analysis:** existing sections, restyled as tables and divided strips, plus a **QC audit** section.

## The Action Verdict (signature component)
Every assistant answer renders in this order:
1. **Verdict bar:** severity color (semantic stripe allowed here), icon, verb in mono caps (`WARN SELLER`, `SUSPEND — LEAD SIGN-OFF REQUIRED`, `ESCALATE TO LEGAL`, `HOLD — NO SOP YET`, `REQUEST BLOCKED`), confidence meter, SOP pill(s).
2. **Do this now:** 3–5 numbered, imperative steps.
3. **Don't:** 1–2 lines that guard against the risky action.
4. **Why:** a 1–2 sentence answer with SOP citations.
5. **QC stamp:** PASS / FLAGGED, with expandable checks (grounded, cited, guardrails, confidence threshold, human-review rule, PII).
6. **Follow-ups:** chips. Feedback: thumbs-up/thumbs-down icons (lucide, not emoji).
For a knowledge gap, the steps give interim guidance plus the gap owner and SLA. For a blocked request, the steps explain why it was blocked and how to rephrase.

## Decision ledger
| Decision | Source | Role rule | Why |
|---|---|---|---|
| Dark graphite canvas | User brief ("futuristic, premium") + ops-console primary | Canvas only | The brief explicitly asks for dark; operator consoles signal seriousness |
| Mint signal accent, no violet | Anti-slop rule #1; console reference | Live + primary action only | Distinctive; reads as "system live"; avoids the AI fingerprint |
| Semantic verdict colors | T&S enforcement severity ladder | Verdicts/status only | Color = action severity, instantly scannable |
| Geist Sans/Mono | Vercel type system | Mono = data/labels only | Technical precision, tabular numbers |
| Sharp radius, hairlines | Console reference | All surfaces | Premium "instrument" feel vs soft SaaS cards |
| Constellation hero bitmap | Media-role rule (#9) + product metaphor | Hero/empty-state only | The picture *is* the product idea: knowledge with gaps |
| Sidebar shell + ⌘K | Linear | Navigation | Feels like a real product, not a demo page |
| Structured chat answers | Support copilots (Fin) + brief | Every answer | Investigators must know the action, not read prose |
| QC stamp + QC audit sampling | T&S QA practice + brief | Answers + Analysis | Shows quality control, automated and human |
