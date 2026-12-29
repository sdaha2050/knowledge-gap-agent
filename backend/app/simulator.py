"""Fake investigator traffic generator.

Plays the curated seed questions in order first (so recurring gap topics reach
the escalation threshold within ~1 minute), then keeps sampling at random so
the demo stays live indefinitely.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
from typing import List, Optional, Set

from .orchestrator import Orchestrator, orchestrator as default_orchestrator, random_case_id
from .store import DATA_DIR

log = logging.getLogger("kga.simulator")
FEEDBACK_RATE = 0.35
QC_AUTO_REVIEW_RATE = 0.7   # share of sampled questions a simulated QA reviewer audits
QC_REVIEWERS = ["QA · Lena Brooks", "QA · Ravi Iyer", "QA · Chloe Martin"]


def load_seed() -> dict:
    return json.loads((DATA_DIR / "seed_questions.json").read_text())


class Simulator:
    def __init__(self, orch: Orchestrator = default_orchestrator, interval_sec: float = 3.0) -> None:
        self.orch = orch
        self.interval_sec = interval_sec
        self.generated = 0
        self._task: Optional[asyncio.Task] = None
        self._inflight: Set[asyncio.Task] = set()
        seed = load_seed()
        self.investigators: List[str] = seed["investigators"]
        self.questions: List[dict] = seed["questions"]
        self._rng = random.Random(42)

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def status(self) -> dict:
        return {"running": self.running, "interval_sec": self.interval_sec, "generated": self.generated}

    def next_question(self) -> dict:
        if self.generated < len(self.questions):
            item = self.questions[self.generated]
        else:
            item = self._rng.choice(self.questions)
        return {
            "text": item["text"],
            "investigator": item.get("investigator") or self._rng.choice(self.investigators),
            "case_id": random_case_id(),
        }

    async def _ask_and_rate(self, item: dict) -> None:
        q = await self.orch.ask(**item)
        if q.id in self.orch.store.qc.queue and self._rng.random() < QC_AUTO_REVIEW_RATE:
            await asyncio.sleep(self._rng.uniform(3.0, 9.0))
            if self.orch.store.get_question(q.id) is q and q.id in self.orch.store.qc.queue:
                # Mostly correct; automated-QC-flagged answers are wrong more often.
                p_ok = 0.92 if (q.qc and q.qc.status == "pass") else 0.6
                ok = self._rng.random() < p_ok
                try:
                    self.orch.qc_review(q.id, "correct" if ok else "incorrect", self._rng.choice(QC_REVIEWERS),
                                        None if ok else "Steps did not match the case facts")
                except (KeyError, ValueError):
                    pass
        # Simulated investigator feedback (~35% of answers get rated). Confident
        # answers are rated helpful more often, like real users would.
        if q.status != "answered" or self._rng.random() >= FEEDBACK_RATE:
            return
        conf = q.confidence or 0.0
        p_helpful = 0.93 if conf >= 0.8 else (0.85 if conf >= 0.65 else 0.70)
        helpful = self._rng.random() < p_helpful
        await asyncio.sleep(self._rng.uniform(0.5, 2.0))
        if self.orch.store.get_question(q.id) is q:  # not reset meanwhile
            self.orch.feedback(q.id, helpful, None if helpful else "Answer did not fit my case")

    async def emit_one(self) -> None:
        item = self.next_question()
        self.generated += 1
        # Fire-and-forget so questions overlap like real traffic.
        task = asyncio.create_task(self._ask_and_rate(item))
        self._inflight.add(task)
        task.add_done_callback(self._inflight.discard)

    async def _loop(self) -> None:
        try:
            while True:
                try:
                    await self.emit_one()
                except Exception:  # never let the demo die
                    log.exception("simulator tick failed")
                await asyncio.sleep(self.interval_sec)
        except asyncio.CancelledError:
            pass

    def start(self, interval_sec: Optional[float] = None) -> dict:
        if interval_sec is not None:
            self.interval_sec = max(0.5, float(interval_sec))
        if not self.running:
            self._task = asyncio.create_task(self._loop())
        return self.status()

    def stop(self) -> dict:
        if self._task is not None:
            self._task.cancel()
            self._task = None
        return self.status()

    def reset(self) -> None:
        self.generated = 0
        self._rng = random.Random(42)


simulator = Simulator()
