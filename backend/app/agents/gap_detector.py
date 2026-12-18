"""GapDetectorAgent - turns low-confidence / needs-human questions into knowledge gaps
and clusters recurring ones (cosine similarity on TF-IDF).

When a cluster reaches ESCALATE_AT questions it is escalated to an SME, and the
CuratorAgent (next in line) drafts a proposed SOP for it.
"""
from __future__ import annotations

import os
from collections import Counter
from typing import List

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from .. import owners, verification
from ..models import UNRESOLVED_STATUSES, GapCluster, now_iso
from ..evals import SIM_WAIT_HOURS
from ..text import GENERIC_TERMS, STOP, SYNONYMS, cluster_tokens, stem, words
from .base import BaseAgent, Blackboard

GAP_CONFIDENCE = 0.55
SIM_THRESHOLD = float(os.getenv("GAP_SIM_THRESHOLD", "0.35"))
ESCALATE_AT = int(os.getenv("GAP_ESCALATE_AT", "3"))
_GENERIC_STEMS = {stem(g) for g in GENERIC_TERMS}


def make_label(texts: List[str], n: int = 3) -> str:
    """Human-readable cluster label: the most frequent specific terms, in reading order."""
    counts: Counter = Counter()
    display: dict = {}
    first_pos: dict = {}
    pos = 0
    for t in texts:
        seen = set()
        for w in words(t):
            for p in w.split("-"):
                pos += 1
                if p.startswith("redacted") or p in STOP or len(p) < 2 or p.isdigit() or stem(p) in _GENERIC_STEMS:
                    continue
                key = SYNONYMS.get(stem(p), stem(p))
                if key in seen:
                    continue
                seen.add(key)
                counts[key] += 1
                display.setdefault(key, p.upper() if len(p) <= 3 and p in ("ai", "vat", "ato", "sku") else p)
                first_pos.setdefault(key, pos)
    top = [k for k, _ in counts.most_common(n)]
    top.sort(key=lambda k: first_pos[k])
    return " ".join(display[k] for k in top) if top else "uncategorized"


MONITORED_STATUSES = ("resolved", "pending_review")


def is_gap_condition(bb: Blackboard) -> bool:
    """Single definition of 'knowledge gap' (also used by the Verifier's dry-run probes)."""
    return bb.verdict != "block" and (bb.abstained or bb.confidence < GAP_CONFIDENCE or bb.verdict == "needs_human")


def best_cluster(text: str, clusters: List[GapCluster], member_texts: dict, statuses=UNRESOLVED_STATUSES) -> tuple:
    """Return (cluster, similarity) of the most similar cluster whose status is in `statuses`."""
    candidates = [c for c in clusters if c.status in statuses]
    docs = [text]
    owners = []
    for c in candidates:
        for t in member_texts.get(c.id, []):
            docs.append(t)
            owners.append(c)
    if not owners:
        return None, 0.0
    # Binary bag-of-words cosine (no IDF): IDF is unstable on a handful of
    # short questions and would down-weight exactly the shared topic words.
    vec = TfidfVectorizer(analyzer=cluster_tokens, use_idf=False, binary=True)
    m = vec.fit_transform(docs)
    sims = linear_kernel(m[0], m[1:]).ravel()
    # Max-link: similarity to the closest member of each cluster.
    best = {}
    for owner, s in zip(owners, sims):
        best[owner.id] = max(best.get(owner.id, 0.0), float(s))
    cid = max(best, key=best.get)
    return next(c for c in candidates if c.id == cid), best[cid]


class GapDetectorAgent(BaseAgent):
    name = "GapDetectorAgent"
    next_agent = "CuratorAgent"

    async def run(self, bb: Blackboard):
        is_gap = is_gap_condition(bb)
        bb.is_gap = is_gap
        if not is_gap:
            memo = self.handoff(bb, "Not a gap - KB covered it.")
            return self.step("No gap - answered from KB" if bb.verdict != "block" else "Skipped (blocked)", message=memo)

        store = bb.store
        q = bb.question
        # Already clustered (e.g. re-answer after SME resolution still uncertain): keep as is.
        if q.gap_cluster_id and q.gap_cluster_id in store.gaps:
            bb.cluster = store.gaps[q.gap_cluster_id]
            memo = self.handoff(bb, f"Question already tracked in {bb.cluster.id}.")
            return self.step(f"Still a gap - already in {bb.cluster.id}", status="warn", message=memo)

        member_texts = {
            c.id: [store.questions[qid].text for qid in c.question_ids if qid in store.questions]
            for c in store.gaps.values()
        }
        cluster, sim = best_cluster(q.text, list(store.gaps.values()), member_texts)
        ts = now_iso()

        # Post-resolution monitoring: a NEW gap that looks like an already-filled
        # gap is evidence the SME answer does not cover the topic.
        done_c, done_sim = best_cluster(q.text, list(store.gaps.values()), member_texts, MONITORED_STATUSES)
        if done_c is not None and done_sim >= SIM_THRESHOLD and done_sim >= sim:
            done_c.question_ids.append(q.id)
            done_c.count = len(done_c.question_ids)
            done_c.last_seen = ts
            done_c.est_hours_saved = round(done_c.count * SIM_WAIT_HOURS, 1)
            q.gap_cluster_id = done_c.id
            reopened = verification.record_regap(store, done_c)
            bb.cluster, bb.cluster_changed = done_c, True
            note = f"Gap matches already-filled {done_c.id} (sim {done_sim:.2f}) - flagged to the Verifier's monitoring."
            if reopened:
                note += f" {done_c.id} REOPENED for {done_c.owner.name if done_c.owner else 'owner'}."
            memo = self.handoff(bb, note)
            return self.step(
                f"Gap after resolution: matches {done_c.id} (sim {done_sim:.2f})" + (" -> REOPENED" if reopened else " -> monitoring"),
                status="warn", cluster_id=done_c.id, similarity=round(done_sim, 3), regap=True,
                reopened=reopened, message=memo,
            )

        if cluster is not None and sim >= SIM_THRESHOLD:
            cluster.question_ids.append(q.id)
            cluster.last_seen = ts
            joined = True
        else:
            cluster = GapCluster(
                id=store.next_gap_id(), label="", category=q.category,
                question_ids=[q.id], first_seen=ts, last_seen=ts,
            )
            store.gaps[cluster.id] = cluster
            joined = False

        texts = (member_texts.get(cluster.id, []) + [q.text]) if joined else [q.text]
        cluster.count = len(cluster.question_ids)
        cluster.sample_questions = texts[:5]
        cluster.label = make_label(texts)
        cats = Counter(store.questions[qid].category for qid in cluster.question_ids if qid in store.questions)
        cluster.category = cats.most_common(1)[0][0] if cats else q.category
        cluster.est_hours_saved = round(cluster.count * SIM_WAIT_HOURS, 1)
        # Route to an owner (re-routed while still open: more questions = better signal).
        if cluster.owner is None or cluster.status == "open":
            owners.assign_owner(cluster, texts, ts)

        if cluster.status == "open" and cluster.count >= ESCALATE_AT:
            cluster.status = "escalated"
            bb.escalated_now = True

        q.gap_cluster_id = cluster.id
        bb.cluster, bb.cluster_changed = cluster, True
        verb = f"joined {cluster.id} (sim {sim:.2f})" if joined else f"opened new cluster {cluster.id}"
        note = f"Gap {verb}; count={cluster.count}; owner {cluster.owner.name} ({cluster.owner.team})."
        if bb.escalated_now:
            note += f" Threshold {ESCALATE_AT} reached - escalating to SME, please draft an SOP."
        memo = self.handoff(bb, note)
        return self.step(
            f"Knowledge gap: {verb}, count {cluster.count}" + (" -> ESCALATED" if bb.escalated_now else ""),
            status="warn",
            cluster_id=cluster.id,
            similarity=round(sim, 3),
            count=cluster.count,
            escalated=bb.escalated_now,
            owner=cluster.owner.model_dump() if cluster.owner else None,
            message=memo,
        )
