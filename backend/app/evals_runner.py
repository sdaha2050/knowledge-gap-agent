"""Offline eval harness: run the golden set through the full agent pipeline.

    python -m app.evals_runner            # prints a table, exits 1 if pass rate < 80%
    python -m app.evals_runner --min 0.9  # custom threshold

Each golden item can assert any of:
  expected_category  - ClassifierAgent output
  expected_citation  - SOP id that must be cited
  expected_verdict   - GuardrailAgent verdict (pass / block / needs_human)
  expected_status    - final question status (answered / gap / blocked / ...)
  expected_redacted  - PII must be removed from the stored question text
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import List, Tuple

os.environ.setdefault("AGENT_DELAY_MS", "0")

from .bus import EventBus  # noqa: E402
from .guardrails import detect_pii  # noqa: E402
from .orchestrator import Orchestrator  # noqa: E402
from .store import DATA_DIR, Store  # noqa: E402


def check(item: dict, q) -> List[Tuple[str, bool, str]]:
    checks = []
    if "expected_category" in item:
        checks.append(("category", q.category == item["expected_category"], q.category))
    if "expected_citation" in item:
        ids = [c.id for c in q.citations]
        checks.append(("citation", item["expected_citation"] in ids, ",".join(ids) or "-"))
    if "expected_verdict" in item:
        checks.append(("verdict", q.guardrail.verdict == item["expected_verdict"], q.guardrail.verdict))
    if "expected_status" in item:
        checks.append(("status", q.status == item["expected_status"], q.status))
    if item.get("expected_redacted"):
        clean = not detect_pii(q.text) and "[REDACTED_" in q.text
        checks.append(("redacted", clean, "yes" if clean else "LEAK"))
    return checks


async def run(min_rate: float) -> int:
    golden = json.loads((DATA_DIR / "golden_set.json").read_text())
    orch = Orchestrator(Store(), EventBus())
    rows, passed = [], 0
    for item in golden:
        q = await orch.ask(item["text"], investigator="Eval Harness", case_id=f"CASE-EVAL-{item['id']}")
        checks = check(item, q)
        ok = all(c[1] for c in checks)
        passed += ok
        detail = "; ".join(f"{n}={'ok' if good else 'FAIL'}({got})" for n, good, got in checks)
        rows.append((item["id"], "PASS" if ok else "FAIL", f"{q.confidence or 0:.2f}", q.status, detail))

    print(f"\n{'ID':<5} {'RESULT':<6} {'CONF':<5} {'STATUS':<12} CHECKS")
    print("-" * 100)
    for r in rows:
        print(f"{r[0]:<5} {r[1]:<6} {r[2]:<5} {r[3]:<12} {r[4]}")
    rate = passed / len(golden) if golden else 0.0
    print("-" * 100)
    print(f"Pass rate: {passed}/{len(golden)} = {rate:.0%}  (threshold {min_rate:.0%})")
    return 0 if rate >= min_rate else 1


def main() -> None:
    ap = argparse.ArgumentParser(description="Knowledge Gap Agent golden-set evals")
    ap.add_argument("--min", type=float, default=0.8, help="minimum pass rate (0-1)")
    args = ap.parse_args()
    sys.exit(asyncio.run(run(args.min)))


if __name__ == "__main__":
    main()
