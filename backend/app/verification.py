"""How we know a filled gap is correct.

When an SME (gap owner) answers a knowledge gap, the answer is NOT trusted
blindly. Six checks run - five automated, one human:

  1. Guardrail scan            SME text has no PII, no prompt-injection text,
                               no blanket / discriminatory enforcement.
  2. Policy conflict check     SME text is compared with the closest existing
                               SOPs; recommending a much harsher action than the
                               SOP for the same situation (e.g. "ban on first
                               offense" vs SOP "warn on first offense") fails.
  3. Re-answer test            the questions that were waiting on the gap are
                               re-run: are they now answered, citing the new
                               article, with higher confidence?
  4. Held-out paraphrase probes 3 reworded versions of the questions are run
                               through the pipeline with no side effects; pass
                               if >= 2/3 are answered citing the new article.
  5. Two-person peer review    the article goes live as "provisional"; a second
                               person (not the resolver) must approve it.
  6. Post-resolution monitoring later matching questions + investigator feedback
                               are tracked; >= 2 new gaps on the topic, or >= 2
                               unhelpful votes that are >= 40% of all votes,
                               automatically reopen the gap.

Score = passed checks / 6. Status:
  verified        peer-approved and every automated check passes
  pending_review  automated checks pass, waiting for the peer reviewer
  at_risk         an automated check failed (reviewer should look closely)
  failed          peer reviewer rejected the answer (gap reopened)
  reopened        post-resolution monitoring reopened the gap
"""
from __future__ import annotations

import os
import re
from typing import Dict, Iterable, List, Optional, Tuple

from . import guardrails as G
from .models import GapCluster, Question, Verification, VerificationCheck

CHECK_GUARDRAIL = "Guardrail scan"
CHECK_CONFLICT = "Policy conflict check"
CHECK_REANSWER = "Re-answer test"
CHECK_PROBES = "Held-out paraphrase probes"
CHECK_PEER = "Two-person peer review"
CHECK_MONITOR = "Post-resolution monitoring"
CHECK_ORDER = [CHECK_GUARDRAIL, CHECK_CONFLICT, CHECK_REANSWER, CHECK_PROBES, CHECK_PEER, CHECK_MONITOR]

REOPEN_REGAPS = int(os.getenv("REOPEN_REGAPS", "2"))
REOPEN_UNHELPFUL = int(os.getenv("REOPEN_UNHELPFUL", "2"))
# ...and those unhelpful votes must be a real share of all votes, so one or two
# grumpy votes among many helpful ones do not reopen a good SOP.
REOPEN_UNHELPFUL_RATE = float(os.getenv("REOPEN_UNHELPFUL_RATE", "0.4"))
PROBES_REQUIRED = 2  # of 3
REANSWER_MIN_RATE = 0.67


def _check(name: str, state: str, detail: str) -> VerificationCheck:
    return VerificationCheck(name=name, passed=state == "pass", state=state, detail=detail)


def set_check(v: Verification, check: VerificationCheck) -> None:
    v.checks = [c for c in v.checks if c.name != check.name] + [check]
    v.checks.sort(key=lambda c: CHECK_ORDER.index(c.name) if c.name in CHECK_ORDER else 99)


def get_check(v: Verification, name: str) -> Optional[VerificationCheck]:
    return next((c for c in v.checks if c.name == name), None)


# ------------------------------------------------------------ 1. guardrails
def guardrail_scan(text: str) -> Tuple[VerificationCheck, bool]:
    """Returns (check, quarantine). Injection / blanket enforcement => quarantine
    (article kept out of retrieval until a peer approves). PII is redacted."""
    problems: List[str] = []
    quarantine = False
    pii = sorted({k for k, _ in G.detect_pii(text)})
    if pii:
        problems.append(f"contained PII ({', '.join(pii)}) - redacted before ingest")
    if G.rule_prompt_injection(text).verdict == G.BLOCK:
        problems.append("contains prompt-injection text")
        quarantine = True
    if G.rule_discriminatory(text).verdict == G.BLOCK:
        problems.append("recommends blanket / discriminatory enforcement")
        quarantine = True
    if problems:
        detail = "SME answer " + "; ".join(problems) + "."
        if quarantine:
            detail += " Held out of retrieval until peer review."
        return _check(CHECK_GUARDRAIL, "fail", detail), quarantine
    return _check(CHECK_GUARDRAIL, "pass", "No PII, no injection text, no blanket or discriminatory enforcement."), False


# ------------------------------------------------------ 2. policy conflicts
SEVERITY: Dict[str, int] = {
    "reinstate": 0, "warn": 1, "remove listing": 1, "hold": 1, "escalate": 1,
    "lock account": 2, "suspend": 2, "ban": 3, "terminate": 3,
}
_FIRST = re.compile(
    r"\bfirst[- ]?(?:time|offen[cs]es?|violations?|strikes?|occurrences?|instances?)\b|\bon (?:a |the )?first\b",
    re.I,
)
_HARSH = re.compile(r"\b(?:ban|banned|banning|terminat\w*|permanent(?:ly)? (?:ban|remov|close)\w*)\b", re.I)
_LATER = re.compile(r"\b(?:repeat\w*|second|third|again|after|prior|subsequent|multiple|confirmed intent)\b", re.I)
_NEG = re.compile(r"\b(?:not|never|no|don't|do not|avoid)\b(?:\W+\w+){0,5}\W*$", re.I)


def _sentences(text: str) -> List[str]:
    from .agents.drafter import TRIGGER_MARKER

    text = text.split(TRIGGER_MARKER, 1)[0]
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+", text) if s.strip()]


def first_offense_action(text: str) -> Tuple[Optional[str], str]:
    from .agents.drafter import extract_action

    for s in _sentences(text):
        if _FIRST.search(s):
            # A harsh verb anywhere in a first-offense sentence counts as the SME's call.
            m = _HARSH.search(s)
            if m and not _NEG.search(s[: m.start()]):
                return ("terminate" if m.group(0).lower().startswith("terminat") else "ban"), s
            a = extract_action(s)
            if a:
                return a, s
    return None, ""


def immediate_harsh_action(text: str) -> Optional[str]:
    """A ban/terminate recommendation with no 'repeat/after review' qualifier."""
    for s in _sentences(text):
        m = _HARSH.search(s)
        if m and not _NEG.search(s[: m.start()]) and not _LATER.search(s):
            return s
    return None


def conflict_check(store, text: str, exclude_id: Optional[str] = None) -> Tuple[VerificationCheck, List[str]]:
    hits = [
        (a, s) for a, s in store.index.search(text, k=4)
        if a.id != exclude_id and a.status == "verified" and s >= 0.05
    ]
    closest = [a.id for a, _ in hits[:3]]
    sme_first, sme_sentence = first_offense_action(text)
    conflicts: List[str] = []
    details: List[str] = []

    if sme_first and SEVERITY.get(sme_first, 1) >= 3:
        for a, _ in hits:
            sop_first, _sent = first_offense_action(a.body)
            if sop_first and SEVERITY.get(sop_first, 1) + 2 <= SEVERITY[sme_first]:
                conflicts.append(a.id)
                details.append(f"SME says '{sme_first}' on a first offense but {a.id} ({a.title}) says '{sop_first}' on a first offense")
                break

    harsh = immediate_harsh_action(text)
    if harsh and not conflicts:
        base = store.article("SOP-ENF-001")
        if base is not None and base.status == "verified":
            conflicts.append(base.id)
            details.append(f"SME recommends an immediate ban/termination but {base.id} ({base.title}) allows a permanent ban only after a suspension review")

    if conflicts:
        return _check(CHECK_CONFLICT, "fail", "; ".join(details) + "."), conflicts
    ref = ", ".join(closest) if closest else "no closely related SOPs"
    return _check(CHECK_CONFLICT, "pass", f"Consistent with the closest existing SOPs ({ref})."), []


# ----------------------------------------------------------- 3. re-answer
def coverage_check(before: Dict[str, Optional[float]], questions: List[Question], article_id: str) -> Tuple[VerificationCheck, dict]:
    n = len(questions)
    citing = [q for q in questions if q.status == "answered" and any(c.id == article_id for c in q.citations)]
    cb = [before.get(q.id) or 0.0 for q in questions]
    ca = [q.confidence or 0.0 for q in questions]
    conf_before = round(sum(cb) / n, 3) if n else None
    conf_after = round(sum(ca) / n, 3) if n else None
    cov = {"pending": n, "answered_citing": len(citing), "conf_before": conf_before, "conf_after": conf_after}
    if n == 0:
        return _check(CHECK_REANSWER, "pass", "No questions were waiting on this gap."), cov
    rate = len(citing) / n
    ok = rate >= REANSWER_MIN_RATE and (conf_after or 0) >= (conf_before or 0)
    detail = (
        f"{len(citing)}/{n} waiting questions now answered citing {article_id} "
        f"({rate:.0%}); avg confidence {conf_before:.2f} -> {conf_after:.2f}."
    )
    return _check(CHECK_REANSWER, "pass" if ok else "fail", detail), cov


# ------------------------------------------------------ 4. paraphrase probes
_REWRITES = [
    (r"\bwarn,? or suspend\??", "what action should I take?"),
    (r"\bwarn, suspend,? or escalate[^?]*\??", "how should I handle this?"),
    (r"\bwhich sop (?:covers|applies to)\b", "what policy applies to"),
    (r"\bwhich sop\b", "what policy"),
    (r"\bwhat action(?: do I take)?\??", "how should this be handled?"),
    (r"\bis it a violation to\b", "does policy allow sellers to"),
    (r"\bis (.+?) a violation\?", r"does \1 break policy?"),
    (r"\bdoes this look like\b", "is this"),
    (r"\bdo we have guidance on\b", "what is the policy on"),
    (r"\bwho handles this\??", "who owns this?"),
    (r"\bis this\b", "would this count as"),
]
_TEMPLATES = ["Need guidance on a case: {q}", "{q} What does the SOP say?", "Investigator question - {q}"]


def offline_paraphrases(texts: List[str], n: int = 3) -> List[str]:
    texts = [t for t in texts if t.strip()] or ["(no question)"]
    out: List[str] = []
    for i in range(n):
        q = texts[i % len(texts)].strip()
        for pat, rep in _REWRITES:
            new = re.sub(pat, rep, q, count=1, flags=re.I)
            if new != q:
                q = new
                break
        q = q[0].lower() + q[1:] if i != 1 and q[:2] != "AI" else q
        p = _TEMPLATES[i % len(_TEMPLATES)].format(q=q)
        if p in out or p in texts:
            p = f"{p} (case {i + 1})"
        out.append(p)
    return out


async def make_paraphrases(texts: List[str], n: int = 3) -> List[str]:
    from . import llm

    if llm.llm_enabled():
        resp = await llm.complete(
            system="Rewrite Trust & Safety investigator questions. Output exactly one paraphrase per line, no numbering.",
            prompt=f"Write {n} different paraphrases (same meaning, different wording) of these questions:\n" + "\n".join(texts[:3]),
            max_tokens=300,
        )
        if resp:
            lines = [re.sub(r"^[\-\d\.\)\s]+", "", line).strip() for line in resp.splitlines()]
            lines = [line for line in lines if len(line) > 15][:n]
            if len(lines) == n:
                return lines
    return offline_paraphrases(texts, n)


def held_out_store(store, article):
    """A throw-away retrieval index where the new article contains ONLY the SME's
    own words - the original questions (trigger phrases) are held out, so the
    probes test whether the SME answer itself covers the topic."""
    from types import SimpleNamespace

    from .agents.drafter import TRIGGER_MARKER
    from .retrieval import KBIndex

    # Title is held out too: it is pre-filled from the cluster label (i.e. from the questions).
    stripped = article.model_copy(update={
        "title": "SME answer", "body": article.body.split(TRIGGER_MARKER, 1)[0].strip(), "quarantined": False,
    })
    if article.quarantined:  # quarantined articles are not retrievable - probes must fail
        arts = store.retrievable()
    else:
        arts = [stripped if a.id == article.id else a for a in store.retrievable()]
    idx = KBIndex()
    idx.build(arts)
    return SimpleNamespace(index=idx, kb=arts)


def probe_check(results: List[dict], article_id: str) -> VerificationCheck:
    ok = sum(1 for r in results if r["answered"] and r["cites_article"])
    state = "pass" if ok >= PROBES_REQUIRED else "fail"
    return _check(
        CHECK_PROBES, state,
        f"{ok}/{len(results)} reworded questions answered citing {article_id} from the SME text alone "
        f"(original questions held out; need {PROBES_REQUIRED}).",
    )


# ---------------------------------------------------------- 5. peer review
def peer_pending(resolved_by: str, backup: Optional[str]) -> VerificationCheck:
    who = f" (suggested: {backup})" if backup else ""
    return _check(CHECK_PEER, "pending", f"Resolved by {resolved_by}. Waiting for a second reviewer{who}; article is provisional.")


def peer_decision(reviewer: str, approve: bool, note: Optional[str]) -> VerificationCheck:
    n = f" Note: {note.strip()}" if note and note.strip() else ""
    if approve:
        return _check(CHECK_PEER, "pass", f"Approved by {reviewer}.{n}")
    return _check(CHECK_PEER, "fail", f"Rejected by {reviewer}; article withdrawn from retrieval, gap reopened.{n}")


# ----------------------------------------------------------- 6. monitoring
def monitoring_check(v: Verification, reopened: bool = False) -> VerificationCheck:
    m = v.monitoring
    detail = (
        f"{m['later_questions']} later matching question(s): {m['answered']} answered, {m['regaps']} new gap(s); "
        f"feedback {m['helpful_votes']} helpful / {m['unhelpful_votes']} unhelpful. "
        f"Auto-reopens at {REOPEN_REGAPS} new gaps or {REOPEN_UNHELPFUL}+ unhelpful votes "
        f"(>= {REOPEN_UNHELPFUL_RATE:.0%} of votes)."
    )
    return _check(CHECK_MONITOR, "fail" if reopened else "pass", ("REOPENED - " if reopened else "Watching - ") + detail)


def _monitor_tripped(v: Verification) -> bool:
    m = v.monitoring
    votes = m["helpful_votes"] + m["unhelpful_votes"]
    bad_feedback = m["unhelpful_votes"] >= REOPEN_UNHELPFUL and m["unhelpful_votes"] / votes >= REOPEN_UNHELPFUL_RATE
    return m["regaps"] >= REOPEN_REGAPS or bad_feedback


# -------------------------------------------------------------- status/score
def recompute(cluster: GapCluster) -> None:
    v = cluster.verification
    if v is None:
        return
    passed = sum(1 for c in v.checks if c.passed)
    v.score = round(passed / len(CHECK_ORDER), 3)
    peer = get_check(v, CHECK_PEER)
    monitor = get_check(v, CHECK_MONITOR)
    automated_fail = any(c.state == "fail" for c in v.checks if c.name not in (CHECK_PEER, CHECK_MONITOR))
    if cluster.status == "reopened":
        v.status = "failed" if (peer and peer.state == "fail") else "reopened"
    elif monitor and monitor.state == "fail":
        v.status = "reopened"
    elif automated_fail:
        v.status = "at_risk"
    elif peer is None or peer.state == "pending":
        v.status = "pending_review"
    else:
        v.status = "verified"


def reopen(cluster: GapCluster) -> None:
    from .owners import restart_sla

    cluster.status = "reopened"
    cluster.reopened_count += 1
    restart_sla(cluster)


def _monitor_update(store, cluster: GapCluster) -> bool:
    """Refresh check 6; reopen the cluster if it tripped. Returns True if reopened now."""
    v = cluster.verification
    if v is None:
        return False
    tripped = cluster.status in ("resolved", "pending_review") and _monitor_tripped(v)
    if tripped:
        reopen(cluster)
    prev = get_check(v, CHECK_MONITOR)
    set_check(v, monitoring_check(v, reopened=tripped or (prev is not None and prev.state == "fail")))
    recompute(cluster)
    return tripped


def record_regap(store, cluster: GapCluster) -> bool:
    v = cluster.verification
    if v is None:
        return False
    v.monitoring["later_questions"] += 1
    v.monitoring["regaps"] += 1
    return _monitor_update(store, cluster)


def record_answer(store, q: Question) -> Optional[GapCluster]:
    """A fresh question answered from a learned article counts as a healthy later match."""
    if q.status != "answered":
        return None
    for c in q.citations:
        cluster = store.cluster_for_article(c.id)
        if cluster is not None and cluster.verification is not None:
            cluster.verification.monitoring["later_questions"] += 1
            cluster.verification.monitoring["answered"] += 1
            _monitor_update(store, cluster)
            return cluster
    return None


def record_feedback(store, q: Question, helpful: bool) -> List[GapCluster]:
    changed: List[GapCluster] = []
    for c in q.citations:
        cluster = store.cluster_for_article(c.id)
        if cluster is not None and cluster.verification is not None and cluster not in changed:
            key = "helpful_votes" if helpful else "unhelpful_votes"
            cluster.verification.monitoring[key] += 1
            _monitor_update(store, cluster)
            changed.append(cluster)
    return changed


def summarize_clusters(clusters: Iterable[GapCluster]) -> dict:
    cs = [c for c in clusters if c.verification is not None]
    n = len(cs)
    verified = sum(1 for c in cs if c.verification.status == "verified")
    reopened = sum(1 for c in cs if c.reopened_count > 0)
    return {
        "filled": n,
        "verified": verified,
        "pct_verified": round(verified / n, 3) if n else 0.0,
        "reopen_rate": round(reopened / n, 3) if n else 0.0,
    }
