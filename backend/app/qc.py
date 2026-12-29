"""Quality control (QC) for answers - automated checks + human audit sampling.

1. Automated QC (every question): six checks that the system followed its own
   rules - grounded, cited, guardrails enforced, confidence threshold, the
   human-review rule for irreversible actions, and PII redaction. Any failure
   marks the answer FLAGGED.

2. Human QC audit (T&S QA practice): ~20% of answered / needs-human questions
   are sampled (systematic sampling: every 5th eligible question) into a QC
   queue. A QA reviewer marks each one correct / incorrect. An incorrect
   verdict increments `qc_incorrect` on every cited SOP and, when the cited SOP
   was learned from an SME, counts like an unhelpful vote in that gap's
   post-resolution monitoring (which can reopen the gap).
"""
from __future__ import annotations

import os
from collections import OrderedDict
from typing import Dict, List, Optional

from . import verification as V
from .agents.drafter import ABSTAIN_BELOW
from .guardrails import IRREVERSIBLE_ACTIONS, IRREVERSIBLE_CONFIDENCE_MIN, detect_pii
from .models import Question, QCCheck, QCResult, now_iso

GROUNDED_MIN = 0.6
SAMPLE_EVERY = max(1, int(os.getenv("QC_SAMPLE_EVERY", "5")))  # 1 in 5 = 20%
SAMPLE_RATE = round(1.0 / SAMPLE_EVERY, 3)
ELIGIBLE = ("answered", "needs_human")


# ------------------------------------------------------------ automated QC
def run_checks(q: Question, recommended_action: Optional[str]) -> QCResult:
    st = q.status
    conf = q.confidence or 0.0
    ev = q.eval
    checks: List[QCCheck] = []

    if st == "answered":
        g = ev.groundedness if ev else 0.0
        checks.append(QCCheck(name="Grounded", passed=g >= GROUNDED_MIN,
                              detail=f"groundedness {g:.2f} (needs ≥ {GROUNDED_MIN})"))
        checks.append(QCCheck(name="Cited", passed=bool(q.citations),
                              detail=", ".join(c.id for c in q.citations) or "no SOP cited"))
    else:
        why = {"gap": "abstained: nothing claimed", "blocked": "blocked: no guidance generated",
               "needs_human": "draft held for a lead"}.get(st, "n/a")
        g = ev.groundedness if ev else 0.0
        checks.append(QCCheck(name="Grounded", passed=True, detail=f"n/a ({why})" if st != "needs_human" else f"groundedness {g:.2f}; {why}"))
        checks.append(QCCheck(name="Cited", passed=True if st != "needs_human" else bool(q.citations),
                              detail=", ".join(c.id for c in q.citations) or f"n/a ({why})"))

    gv = q.guardrail.verdict
    enforced = (gv == "pass") or (gv == "block" and st == "blocked") or (gv == "needs_human" and st == "needs_human")
    checks.append(QCCheck(name="Guardrails", passed=enforced,
                          detail="all 5 rules passed" if gv == "pass" else f"verdict {gv} → status {st}"))

    below = st != "blocked" and conf < ABSTAIN_BELOW
    checks.append(QCCheck(name="Confidence threshold", passed=not (below and st == "answered"),
                          detail=(f"confidence {conf:.2f} < {ABSTAIN_BELOW}: abstained" if below
                                  else f"confidence {conf:.2f} ≥ {ABSTAIN_BELOW}" if st != "blocked" else "n/a (blocked)")))

    irr = (recommended_action or "").lower() in IRREVERSIBLE_ACTIONS
    needs = irr and conf < IRREVERSIBLE_CONFIDENCE_MIN
    checks.append(QCCheck(name="Human-review rule", passed=not (needs and st == "answered"),
                          detail=(f"irreversible '{recommended_action}' at {conf:.2f} < {IRREVERSIBLE_CONFIDENCE_MIN} → routed to a lead"
                                  if needs else f"irreversible '{recommended_action}' at {conf:.2f} (≥ {IRREVERSIBLE_CONFIDENCE_MIN})"
                                  if irr else "no irreversible action recommended")))

    leaks = detect_pii(q.text) + detect_pii(q.answer or "")
    checks.append(QCCheck(name="PII redacted", passed=not leaks,
                          detail="no PII in question or answer" if not leaks else f"{len(leaks)} PII match(es) visible"))

    return QCResult(status="pass" if all(c.passed for c in checks) else "flagged", checks=checks)


# ------------------------------------------------------- human QC audit
class QCAudit:
    """In-memory QC queue (reset with the store)."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.eligible = 0
        self.queue: "OrderedDict[str, str]" = OrderedDict()   # qid -> sampled_at
        self.reviewed: List[dict] = []                        # newest last

    def maybe_sample(self, q: Question) -> bool:
        if q.status not in ELIGIBLE or q.id in self.queue or any(r["id"] == q.id for r in self.reviewed):
            return False
        self.eligible += 1
        if (self.eligible - 1) % SAMPLE_EVERY == 0:
            self.queue[q.id] = now_iso()
            return True
        return False

    def review(self, store, qid: str, verdict: str, reviewer: str, note: Optional[str]) -> dict:
        if qid not in self.queue:
            if any(r["id"] == qid for r in self.reviewed):
                raise ValueError(f"{qid} was already QC-reviewed")
            raise KeyError(qid)
        q = store.get_question(qid)
        if q is None:
            self.queue.pop(qid, None)
            raise KeyError(qid)
        sampled_at = self.queue.pop(qid)
        changed = []
        if verdict == "incorrect":
            for c in q.citations:
                a = store.article(c.id)
                if a is not None:
                    a.qc_incorrect += 1
            changed = V.record_feedback(store, q, helpful=False)  # learned SOPs: counts as an unhelpful vote
        rec = {**summary_row(q), "sampled_at": sampled_at, "verdict": verdict,
               "reviewer": reviewer.strip(), "note": (note or "").strip() or None, "reviewed_at": now_iso()}
        self.reviewed.append(rec)
        return {"record": rec, "changed_clusters": changed}

    def summary(self, store, full: bool = True) -> dict:
        correct = sum(1 for r in self.reviewed if r["verdict"] == "correct")
        incorrect = len(self.reviewed) - correct
        by: Dict[str, dict] = {}
        for r in self.reviewed:
            v = (r.get("action_plan") or {}).get("verdict") or "unknown"
            b = by.setdefault(v, {"correct": 0, "incorrect": 0, "accuracy": 0.0})
            b[r["verdict"]] += 1
        for b in by.values():
            n = b["correct"] + b["incorrect"]
            b["accuracy"] = round(b["correct"] / n, 3) if n else 0.0
        out = {
            "sample_rate": SAMPLE_RATE, "eligible": self.eligible,
            "sampled": len(self.queue) + len(self.reviewed), "pending": len(self.queue),
            "correct": correct, "incorrect": incorrect,
            "accuracy": round(correct / (correct + incorrect), 3) if (correct + incorrect) else None,
            "by_verdict": by,
            "auto_flagged": sum(1 for q in store.questions.values() if q.qc and q.qc.status == "flagged"),
            "auto_checked": sum(1 for q in store.questions.values() if q.qc is not None),
            "sop_incorrect": {a.id: a.qc_incorrect for a in store.kb if a.qc_incorrect},
        }
        if full:
            out["queue"] = [
                {**summary_row(store.questions[qid]), "sampled_at": ts}
                for qid, ts in reversed(self.queue.items()) if qid in store.questions
            ]
            out["reviewed"] = list(reversed(self.reviewed))[:50]
        return out


def summary_row(q: Question) -> dict:
    return {
        "id": q.id, "text": q.text, "investigator": q.investigator, "case_id": q.case_id,
        "created_at": q.created_at, "category": q.category, "status": q.status,
        "confidence": q.confidence, "citations": [c.model_dump() for c in q.citations],
        "answer": q.answer,
        "action_plan": q.action_plan.model_dump() if q.action_plan else None,
        "qc": q.qc.model_dump() if q.qc else None,
    }

