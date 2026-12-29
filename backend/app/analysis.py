"""GET /api/analysis - the T&S leader's view.

Answers four questions:
  1. What do investigators ask most?           -> top_topics, top_questions
  2. Which questions are knowledge gaps?       -> gap_questions
  3. Who owns each gap, and are they on time?  -> owners
  4. How do we know a filled gap is correct?   -> verification
plus investigator feedback (helpful rate) and a headline summary.
"""
from __future__ import annotations

import re
from collections import Counter, OrderedDict, defaultdict
from typing import Dict, List

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from .agents.gap_detector import SIM_THRESHOLD, make_label
from .models import UNRESOLVED_STATUSES, GapCluster, Question
from .text import cluster_tokens
from .verification import summarize_clusters

MAX_QUESTIONS = 600  # analyse the most recent N questions (keeps it O(ms))
GAP_STATUSES = ("gap", "needs_human")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", text.lower())).strip()


def _rate(n: int, d: int) -> float:
    return round(n / d, 3) if d else 0.0


def _top_sop(qs: List[Question]) -> dict | None:
    c: Counter = Counter()
    titles: Dict[str, str] = {}
    for q in qs:
        if q.status == "answered" and q.citations:
            c[q.citations[0].id] += 1
            titles[q.citations[0].id] = q.citations[0].title
    if not c:
        return None
    sid, n = c.most_common(1)[0]
    return {"id": sid, "title": titles[sid], "count": n}


def _group_stats(qs: List[Question]) -> dict:
    n = len(qs)
    answered = sum(1 for q in qs if q.status == "answered")
    gaps = sum(1 for q in qs if q.status in GAP_STATUSES)
    confs = [q.confidence for q in qs if q.confidence is not None]
    return {
        "count": n,
        "answered_rate": _rate(answered, n),
        "gap_rate": _rate(gaps, n),
        "avg_confidence": round(sum(confs) / len(confs), 3) if confs else 0.0,
        "top_sop": _top_sop(qs),
    }


def _cluster_texts(texts: List[str]) -> List[List[int]]:
    """Greedy max-link clustering (same similarity as the GapDetector)."""
    if not texts:
        return []
    vec = TfidfVectorizer(analyzer=cluster_tokens, use_idf=False, binary=True)
    try:
        m = vec.fit_transform(texts)
    except ValueError:  # empty vocabulary
        return [[i] for i in range(len(texts))]
    sims = linear_kernel(m, m)
    groups: List[List[int]] = []
    for i in range(len(texts)):
        best, best_s = -1, 0.0
        for gi, g in enumerate(groups):
            s = max(sims[i, j] for j in g)
            if s > best_s:
                best, best_s = gi, s
        if best >= 0 and best_s >= SIM_THRESHOLD:
            groups[best].append(i)
        else:
            groups.append([i])
    return groups


def build_analysis(store) -> dict:
    gaps: Dict[str, GapCluster] = store.gaps
    all_qs = [q for q in store.questions.values() if q.status != "processing"][-MAX_QUESTIONS:]
    asked = [q for q in all_qs if q.status != "blocked"]  # blocked = attacks, not real questions

    # ---- distinct question intents (simulator replays texts; dedupe near-identical wording)
    by_text: "OrderedDict[str, List[Question]]" = OrderedDict()
    for q in asked:
        by_text.setdefault(_norm(q.text), []).append(q)
    keys = list(by_text.keys())
    reps = [by_text[k][-1].text for k in keys]

    top_questions = []
    for k, rep in zip(keys, reps):
        qs = by_text[k]
        st = _group_stats(qs)
        top_questions.append({
            "text": rep, "category": qs[-1].category, "latest_status": qs[-1].status,
            "last_asked": qs[-1].created_at, **st,
        })
    top_questions.sort(key=lambda t: t["last_asked"], reverse=True)
    top_questions.sort(key=lambda t: -t["count"])
    top_questions = top_questions[:10]

    # ---- topics: cluster the distinct intents, weight by how often each was asked
    topics = []
    for gi, g in enumerate(_cluster_texts(reps)):
        qs = [q for i in g for q in by_text[keys[i]]]
        st = _group_stats(qs)
        ranked = sorted(g, key=lambda i: -len(by_text[keys[i]]))
        cats = Counter(q.category for q in qs)
        gap_ids = Counter(q.gap_cluster_id for q in qs if q.gap_cluster_id and q.gap_cluster_id in gaps)
        gcid = gap_ids.most_common(1)[0][0] if gap_ids else None
        gc = gaps.get(gcid) if gcid else None
        topics.append({
            "id": f"T{gi + 1}",
            "label": make_label([reps[i] for i in ranked]),
            "category": cats.most_common(1)[0][0],
            "sample_questions": [reps[i] for i in ranked[:3]],
            "is_gap": st["gap_rate"] >= 0.5,
            "gap_cluster_id": gcid,
            "gap_status": gc.status if gc else None,
            "owner": ({"name": gc.owner.name, "team": gc.owner.team} if gc and gc.owner else None),
            **st,
        })
    topics.sort(key=lambda t: -t["count"])
    top_topics = topics[:10]

    # ---- every open gap question
    gap_questions = []
    for q in reversed(all_qs):
        if q.status not in GAP_STATUSES:
            continue
        c = gaps.get(q.gap_cluster_id) if q.gap_cluster_id else None
        gap_questions.append({
            "id": q.id, "text": q.text, "investigator": q.investigator, "case_id": q.case_id,
            "created_at": q.created_at, "category": q.category, "status": q.status,
            "confidence": q.confidence, "cluster_id": c.id if c else None,
            "cluster_label": c.label if c else None, "cluster_status": c.status if c else None,
            "owner": c.owner.name if c and c.owner else None,
            "owner_team": c.owner.team if c and c.owner else None,
            "overdue": bool(c.overdue) if c else False,
        })

    # ---- owners: workload + SLA
    per: Dict[str, dict] = {}
    for c in gaps.values():
        if not c.owner:
            continue
        o = per.setdefault(c.owner.name, {
            "name": c.owner.name, "team": c.owner.team, "backup": c.owner.backup,
            "sla_hours": c.owner.sla_hours, "clusters": 0, "open": 0, "escalated": 0,
            "pending_review": 0, "resolved": 0, "reopened": 0, "overdue": 0,
            "waiting_questions": 0, "est_hours_saved": 0.0, "_ttr": [], "_on_time": [],
        })
        o["clusters"] += 1
        o[c.status] += 1
        if c.overdue:
            o["overdue"] += 1
        if c.status in UNRESOLVED_STATUSES:
            o["waiting_questions"] += sum(
                1 for qid in c.question_ids
                if qid in store.questions and store.questions[qid].status in GAP_STATUSES
            )
        if c.status in ("resolved", "pending_review"):
            o["est_hours_saved"] += c.est_hours_saved
        if c.time_to_resolve_hours is not None:
            o["_ttr"].append(c.time_to_resolve_hours)
            o["_on_time"].append(c.time_to_resolve_hours <= c.owner.sla_hours)
    owners = []
    for o in per.values():
        ttr, on_time = o.pop("_ttr"), o.pop("_on_time")
        o["avg_time_to_resolve_hours"] = round(sum(ttr) / len(ttr), 1) if ttr else None
        o["on_time_rate"] = _rate(sum(on_time), len(on_time)) if on_time else None
        o["est_hours_saved"] = round(o["est_hours_saved"], 1)
        owners.append(o)
    owners.sort(key=lambda o: (-o["overdue"], -(o["open"] + o["escalated"] + o["reopened"]), o["name"]))

    # ---- verification of filled gaps
    verification = []
    for c in gaps.values():
        v = c.verification
        if v is None:
            continue
        verification.append({
            "cluster_id": c.id, "label": c.label, "cluster_status": c.status,
            "owner": c.owner.name if c.owner else None, "owner_team": c.owner.team if c.owner else None,
            "resolved_by": c.resolved_by, "reviewer": v.reviewer, "article_id": v.article_id,
            "status": v.status, "score": v.score, "checks": [ch.model_dump() for ch in v.checks],
            "time_to_resolve_hours": c.time_to_resolve_hours, "reopened_count": c.reopened_count,
            "coverage": v.coverage, "probes": v.probes, "monitoring": v.monitoring, "conflicts": v.conflicts,
        })
    order = {"reopened": 0, "failed": 1, "at_risk": 2, "pending_review": 3, "verified": 4}
    verification.sort(key=lambda x: (order.get(x["status"], 9), x["cluster_id"]))

    # ---- investigator feedback
    by_cat: Dict[str, Dict[str, float]] = defaultdict(lambda: {"helpful": 0, "unhelpful": 0})
    rated = 0
    for q in all_qs:
        h, u = q.feedback.helpful_votes, q.feedback.unhelpful_votes
        if h or u:
            rated += 1
            by_cat[q.category]["helpful"] += h
            by_cat[q.category]["unhelpful"] += u
    th = sum(int(v["helpful"]) for v in by_cat.values())
    tu = sum(int(v["unhelpful"]) for v in by_cat.values())
    feedback = {
        "helpful": th, "unhelpful": tu, "rated_questions": rated,
        "helpful_rate": _rate(th, th + tu),
        "by_category": {
            k: {"helpful": int(v["helpful"]), "unhelpful": int(v["unhelpful"]),
                "helpful_rate": _rate(int(v["helpful"]), int(v["helpful"] + v["unhelpful"]))}
            for k, v in sorted(by_cat.items())
        },
    }

    ttrs = [c.time_to_resolve_hours for c in gaps.values() if c.time_to_resolve_hours is not None]
    summary = {
        "questions": len(asked),
        "distinct_questions": len(keys),
        "gap_questions": len(gap_questions),
        "open_gaps": sum(1 for c in gaps.values() if c.status in UNRESOLVED_STATUSES),
        "overdue_gaps": sum(1 for c in gaps.values() if c.overdue),
        "avg_time_to_resolve_hours": round(sum(ttrs) / len(ttrs), 1) if ttrs else None,
        "helpful_rate": feedback["helpful_rate"],
        **summarize_clusters(gaps.values()),
    }
    return {
        "summary": summary,
        "top_topics": top_topics,
        "top_questions": top_questions,
        "gap_questions": gap_questions,
        "owners": owners,
        "verification": verification,
        "feedback": feedback,
        "qc": store.qc.summary(store, full=False),
    }
