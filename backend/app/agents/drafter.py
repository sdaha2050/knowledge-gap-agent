"""DrafterAgent - writes a grounded answer that cites SOP ids, and computes confidence.

Confidence blends two signals:
  * retrieval strength  - cosine score of the best article
  * coverage            - share of the question's *specific* terms (not generic
                          T&S words like "seller"/"suspend") found in that article
A question about "AI-generated product images" may retrieve the warn/suspend
matrix (shared words "seller", "suspend"), but coverage of "AI", "generated",
"images" is ~0 -> low confidence -> the Drafter abstains and the GapDetector
logs a knowledge gap instead of hallucinating an answer.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .. import llm
from ..models import Citation
from ..text import content_tokens, specific_tokens
from .base import BaseAgent, Blackboard

ABSTAIN_BELOW = 0.55
SCORE_SATURATION = 0.30  # cosine score treated as "strong" retrieval

_ACTION_MAP = [
    (r"\bwarn(ing|ed)?\b", "warn"),
    (r"\bsuspen(d|sion)\b", "suspend"),
    (r"\b(permanent )?ban\b(?! evasion)", "ban"),
    (r"\bterminat", "terminate"),
    (r"\bremov(e|al)\b", "remove listing"),
    (r"\bescalat", "escalate"),
    (r"\block(ed)? (the )?account", "lock account"),
    (r"\breinstat", "reinstate"),
    (r"\bhold\b", "hold"),
]
_NEGATION = re.compile(r"\b(not|never|no|don't|do not)\b(\W+\w+){0,5}\W*$", re.I)


TRIGGER_MARKER = "Applies to questions like:"
PROVISIONAL_PREFIX = "[Provisional SOP — pending peer review]"


def _sentences(body: str) -> List[str]:
    # Learned articles carry trigger phrases for retrieval; never quote them back.
    body = body.split(TRIGGER_MARKER, 1)[0]
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]


def _best_sentences(question: str, body: str, n: int = 2) -> List[Tuple[int, str, float]]:
    q = set(content_tokens(question))
    scored = []
    for i, s in enumerate(_sentences(body)):
        toks = set(content_tokens(s))
        overlap = len(q & toks) / (len(q) or 1)
        scored.append((i, s, overlap))
    top = sorted(scored, key=lambda t: -t[2])[:n]
    return top


def extract_action(sentence: str) -> Optional[str]:
    """First non-negated enforcement action mentioned in a sentence."""
    best: Optional[Tuple[int, str]] = None
    for pat, action in _ACTION_MAP:
        for m in re.finditer(pat, sentence, re.I):
            if _NEGATION.search(sentence[: m.start()]):
                continue
            if best is None or m.start() < best[0]:
                best = (m.start(), action)
            break
    return best[1] if best else None


def compute_confidence(question: str, article_text: str, score: float) -> Tuple[float, float]:
    spec = set(specific_tokens(question))
    art = set(content_tokens(article_text))
    strength = min(1.0, score / SCORE_SATURATION)
    coverage = (len(spec & art) / len(spec)) if spec else strength
    conf = 0.10 + 0.45 * strength + 0.45 * coverage
    return round(min(conf, 0.99), 3), round(coverage, 3)


class DrafterAgent(BaseAgent):
    name = "DrafterAgent"
    next_agent = "GuardrailAgent"

    async def run(self, bb: Blackboard):
        if not bb.retrieved:
            bb.abstained, bb.confidence, bb.answer = True, 0.05, (
                "No SOP in the knowledge base covers this. Logged as a knowledge gap for the policy team."
            )
            memo = self.handoff(bb, "Abstained: nothing retrieved.")
            return self.step("Abstained - nothing to ground on", status="warn", confidence=bb.confidence, message=memo)

        top, top_score = bb.retrieved[0]
        conf, coverage = compute_confidence(bb.clean_text, f"{top.title} {top.body}", top_score)
        bb.confidence, bb.coverage = conf, coverage

        if conf < ABSTAIN_BELOW:
            bb.abstained = True
            bb.answer = (
                f"No SOP in the knowledge base confidently covers this (closest: {top.id} "
                f"'{top.title}', confidence {conf:.2f}). Logged as a knowledge gap so a policy SME "
                "can answer it once for everyone - no SIM ticket needed. Until then, prefer the "
                "least severe reversible action (SOP-GEN-001)."
            )
            memo = self.handoff(bb, f"Abstaining: confidence {conf:.2f} < {ABSTAIN_BELOW} (coverage {coverage:.2f}).")
            return self.step(
                f"Abstained - confidence {conf:.2f} below {ABSTAIN_BELOW}",
                status="warn",
                confidence=conf,
                coverage=coverage,
                closest=top.id,
                message=memo,
            )

        # ---- grounded answer from the best article(s) ----
        picks = _best_sentences(bb.clean_text, top.body, n=2)
        lead = picks[0][1] if picks else ""
        ordered = " ".join(s for _, s, _ in sorted(picks, key=lambda t: t[0]))
        parts = [f"Per {top.id} ({top.title}): {ordered}"]
        cited = [top.id]
        if len(bb.retrieved) > 1:
            second, s2 = bb.retrieved[1]
            if s2 >= 0.6 * top_score and s2 >= 0.10:
                extra = _best_sentences(bb.clean_text, second.body, n=1)
                if extra:
                    parts.append(f"Also see {second.id} ({second.title}): {extra[0][1]}")
                    cited.append(second.id)

        action = extract_action(lead) or extract_action(ordered)
        answer = "\n".join(parts)

        # Optional: let Claude polish the wording - still grounded on the same articles.
        used_llm = False
        if llm.llm_enabled():
            context = "\n\n".join(
                f"[{a.id}] {a.title}: {a.body}" for a, _ in bb.retrieved if a.id in cited
            )
            polished = await llm.complete(
                system=(
                    "You are a Trust & Safety policy assistant. Answer ONLY from the SOP excerpts given. "
                    "Cite SOP ids in square brackets. 2-4 sentences. End with a line "
                    "'Recommended action: <action>'. Never recommend actions not supported by the SOPs."
                ),
                prompt=f"SOP excerpts:\n{context}\n\nInvestigator question: {bb.clean_text}",
            )
            if polished and any(cid in polished for cid in cited):
                answer, used_llm = polished, True
                m = re.search(r"recommended action:\s*(.+)", polished, re.I)
                if m:
                    action = extract_action(m.group(1)) or action

        if action:
            answer += f"\nRecommended action: {action}."
        provisional = top.status == "provisional"
        if provisional:
            # Two-person rule: an SME answer not yet peer-reviewed is served, but labelled.
            answer = f"{PROVISIONAL_PREFIX} {answer}"
        bb.answer, bb.cited_ids, bb.recommended_action = answer, cited, action
        bb.question.citations = [
            Citation(id=a.id, title=a.title, score=round(s, 3)) for a, s in bb.retrieved if a.id in cited
        ]
        memo = self.handoff(
            bb,
            f"Draft cites {', '.join(cited)}; confidence {conf:.2f}; recommended action: {action or 'none'}. Please check it.",
        )
        return self.step(
            f"Drafted answer citing {', '.join(cited)} (confidence {conf:.2f})",
            confidence=conf,
            coverage=coverage,
            recommended_action=action,
            llm=used_llm,
            provisional=provisional,
            message=memo,
        )
