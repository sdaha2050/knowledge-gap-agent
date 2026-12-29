"""In-memory application state (questions, gap clusters, knowledge base).

A real deployment would use Postgres + a vector DB; for a demo on Render's
free plan, process memory is simpler and resets cleanly with POST /api/reset.
"""
from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional

from .models import GapCluster, KBArticle, Question, now_iso
from .retrieval import KBIndex

DATA_DIR = Path(__file__).parent / "data"


def load_seed_kb() -> List[KBArticle]:
    from .owners import category_owner  # local import: owners imports models

    raw = json.loads((DATA_DIR / "sop_kb.json").read_text())
    ts = now_iso()
    out = []
    for a in raw:
        o = category_owner(a["category"])
        out.append(KBArticle(source="seed", status="verified", owner=f"{o.name} ({o.team})", created_at=ts, **a))
    return out


class Store:
    def __init__(self) -> None:
        self.generation = 0  # bumped on reset so in-flight work can be discarded
        self.reset()

    def reset(self) -> None:
        self.generation += 1
        self.kb: List[KBArticle] = load_seed_kb()
        self.index = KBIndex()
        self.reindex()
        self.questions: "OrderedDict[str, Question]" = OrderedDict()
        self.gaps: "OrderedDict[str, GapCluster]" = OrderedDict()
        self._q_seq = 0
        self._gap_seq = 0
        self._learned_seq = 0
        self._probe_seq = 0
        from .qc import QCAudit  # local import: qc imports models/verification
        self.qc = QCAudit()       # human QC audit queue (qc.py)
        self.chat_sessions: Dict[str, str] = {}  # session_id -> case_id (Copilot)

    # ---- ids ----
    def next_question_id(self) -> str:
        self._q_seq += 1
        return f"Q-{self._q_seq:04d}"

    def next_gap_id(self) -> str:
        self._gap_seq += 1
        return f"GAP-{self._gap_seq:03d}"

    def next_probe_id(self) -> str:
        self._probe_seq += 1
        return f"PROBE-{self._probe_seq:04d}"

    def next_learned_id(self) -> str:
        self._learned_seq += 1
        return f"SOP-LRN-{self._learned_seq:03d}"

    # ---- questions ----
    def add_question(self, q: Question) -> None:
        self.questions[q.id] = q

    def list_questions(self, limit: int = 50) -> List[Question]:
        items = list(self.questions.values())[::-1]
        return items[: max(0, limit)]

    def get_question(self, qid: str) -> Optional[Question]:
        return self.questions.get(qid)

    # ---- KB ----
    def retrievable(self) -> List[KBArticle]:
        """Articles the Retriever may use: verified + provisional, never rejected/quarantined."""
        return [a for a in self.kb if a.status != "rejected" and not a.quarantined]

    def reindex(self) -> None:
        self.index.build(self.retrievable())

    def add_article(self, article: KBArticle) -> None:
        self.kb.append(article)
        self.reindex()  # re-index: continuous learning

    def cluster_for_article(self, aid: str) -> Optional[GapCluster]:
        return next((c for c in self.gaps.values() if c.article_id == aid), None)

    def article(self, aid: str) -> Optional[KBArticle]:
        return next((a for a in self.kb if a.id == aid), None)

    # ---- gaps ----
    def list_gaps(self) -> List[GapCluster]:
        order = {"reopened": 0, "escalated": 1, "pending_review": 2, "open": 3, "resolved": 4}
        return sorted(self.gaps.values(), key=lambda g: (order[g.status], -g.count, g.id))

    def all_questions(self) -> Dict[str, Question]:
        return self.questions


store = Store()
