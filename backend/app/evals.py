"""Online evals: per-answer scores + an aggregate EvalSummary.

Per answer:
  groundedness     share of the answer's content terms that appear in the cited SOPs
                   (cheap proxy for "no hallucinated claims")
  relevance        cosine similarity between question and the cited article(s)
  citation_present at least one SOP id cited
  guardrail_pass   guardrail verdict == pass
  overall          mean of the four (booleans as 0/1)
"""
from __future__ import annotations

import re
from typing import Iterable, List, Optional

from .models import AnswerEval, EvalSummary, KBArticle, Question
from .text import content_tokens

SIM_WAIT_HOURS = 4.0  # avg hours an investigator waits on a SIM ticket

_BOILERPLATE = re.compile(
    r"\[DRAFT - pending human review\]|\[Provisional SOP[^\]]*\]|Per SOP-[A-Z]+-\d+|Also see SOP-[A-Z]+-\d+|Recommended action:.*",
    re.I,
)


def groundedness(answer: Optional[str], cited: List[KBArticle]) -> float:
    if not answer or not cited:
        return 0.0
    body = _BOILERPLATE.sub(" ", answer)
    for a in cited:  # titles in parentheses are fine
        body = body.replace(f"({a.title})", " ")
    ans = content_tokens(body)
    if not ans:
        return 0.0
    support = set()
    for a in cited:
        support |= set(content_tokens(f"{a.title} {a.body}"))
    return round(sum(1 for t in ans if t in support) / len(ans), 3)


def score_answer(
    *,
    answer: Optional[str],
    cited: List[KBArticle],
    relevance: float,
    verdict: str,
) -> AnswerEval:
    g = groundedness(answer, cited)
    cp = bool(cited)
    gp = verdict == "pass"
    rel = round(max(0.0, min(1.0, relevance)), 3)
    overall = round((g + rel + float(cp) + float(gp)) / 4.0, 3)
    return AnswerEval(groundedness=g, relevance=rel, citation_present=cp, guardrail_pass=gp, overall=overall)


def summarize(questions: Iterable[Question]) -> EvalSummary:
    done = [q for q in questions if q.status != "processing"]
    n = len(done)
    if n == 0:
        return EvalSummary(by_category={})
    answered = [q for q in done if q.status == "answered"]
    blocked = [q for q in done if q.status == "blocked"]
    needs_h = [q for q in done if q.status == "needs_human"]
    gaps = [q for q in done if q.status == "gap"]
    confs = [q.confidence for q in done if q.confidence is not None and q.status != "blocked"]
    grounded = [q.eval.groundedness for q in done if q.eval and q.eval.citation_present]
    by_cat: dict = {}
    for q in done:
        by_cat[q.category] = by_cat.get(q.category, 0) + 1
    return EvalSummary(
        total=n,
        answered_rate=round(len(answered) / n, 3),
        avg_confidence=round(sum(confs) / len(confs), 3) if confs else 0.0,
        avg_groundedness=round(sum(grounded) / len(grounded), 3) if grounded else 0.0,
        guardrail_block_rate=round(len(blocked) / n, 3),
        needs_human_rate=round(len(needs_h) / n, 3),
        gap_rate=round(len(gaps) / n, 3),
        hours_saved=round(len(answered) * SIM_WAIT_HOURS, 1),
        by_category=by_cat,
    )
