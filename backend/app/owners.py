"""Gap ownership: who must answer a knowledge gap, and by when.

Routing rule (data/owners.json):
  1. Keyword overrides - the owner whose keywords appear most often in the
     cluster's questions (ties -> first entry). e.g. "VAT" -> Tax Compliance Policy.
  2. Otherwise the default owner of the cluster's category.
Each owner has a backup (default peer reviewer) and an SLA in demo-clock hours.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import List, Optional

from . import clock
from .models import GapCluster, Owner

_PATH = __import__("pathlib").Path(__file__).parent / "data" / "owners.json"


@lru_cache(maxsize=1)
def directory() -> dict:
    return json.loads(_PATH.read_text())


def _owner(raw: dict, routed_by: str) -> Owner:
    return Owner(
        name=raw["name"], team=raw["team"], backup=raw["backup"],
        sla_hours=float(raw.get("sla_hours", 48)), routed_by=routed_by,
    )


def _hits(keyword: str, text: str) -> int:
    return len(re.findall(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", text))


def route(texts: List[str], category: str) -> Owner:
    """Pick the owner for a set of question texts + category."""
    d = directory()
    low = " ".join(texts).lower()
    best, best_hits, best_kw = None, 0, ""
    for entry in d["keywords"]:
        hits, kw_hit = 0, ""
        for kw in entry["keywords"]:
            n = _hits(kw, low)
            if n and not kw_hit:
                kw_hit = kw
            hits += n
        if hits > best_hits:
            best, best_hits, best_kw = entry, hits, kw_hit
    if best is not None:
        return _owner(best["owner"], f"keyword '{best_kw}'")
    raw = d["categories"].get(category) or d["default"]
    return _owner(raw, f"category default ({category})")


def category_owner(category: str) -> Owner:
    d = directory()
    return _owner(d["categories"].get(category) or d["default"], f"category default ({category})")


def assign_owner(cluster: GapCluster, texts: Optional[List[str]] = None, now_iso: Optional[str] = None) -> GapCluster:
    """(Re)assign the owner of a gap cluster and start its SLA clock.

    Called by the GapDetector when a cluster is created, and again while the
    cluster is still 'open' (more questions = better routing signal). The SLA
    clock keeps its original start unless the owner changes team.
    """
    owner = route(texts if texts is not None else cluster.sample_questions, cluster.category)
    changed = cluster.owner is None or cluster.owner.team != owner.team
    cluster.owner = owner
    if changed or not cluster.assigned_at:
        cluster.assigned_at = now_iso or clock.now_iso()
    cluster.sla_due = clock.due_iso(cluster.assigned_at, owner.sla_hours)
    return cluster


def restart_sla(cluster: GapCluster) -> None:
    """Reopened gaps get a fresh SLA for the same owner."""
    cluster.assigned_at = clock.now_iso()
    if cluster.owner:
        cluster.sla_due = clock.due_iso(cluster.assigned_at, cluster.owner.sla_hours)
