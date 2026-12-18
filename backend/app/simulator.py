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

    async def emit_one(self) -> None:
        item = self.next_question()
        self.generated += 1
        # Fire-and-forget so questions overlap like real traffic.
        task = asyncio.create_task(self.orch.ask(**item))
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
