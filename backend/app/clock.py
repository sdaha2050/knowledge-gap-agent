"""Demo clock for SLA maths.

Real SLAs are measured in hours/days, a live demo lasts minutes. The demo
clock runs DEMO_CLOCK_SPEEDUP times faster than real time *for SLA and
time-to-resolve figures only* (default 60: 1 real minute = 1 SLA hour), so an
unresolved gap visibly goes overdue during a 10-minute walkthrough.
Set DEMO_CLOCK_SPEEDUP=1 for real-time behaviour.

Tests inject time with `set_now(...)`.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

SPEEDUP = max(1e-6, float(os.getenv("DEMO_CLOCK_SPEEDUP", "60")))
_override: Optional[datetime] = None


def utcnow() -> datetime:
    return _override or datetime.now(timezone.utc)


def set_now(dt: Optional[datetime]) -> None:
    """Freeze the clock (tests). Pass None to return to real time."""
    global _override
    _override = dt


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def now_iso() -> str:
    return iso(utcnow())


def parse(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def sla_hours_between(start_iso: str, end: Optional[datetime] = None) -> float:
    """Elapsed time in *demo-clock* hours."""
    end = end or utcnow()
    return (end - parse(start_iso)).total_seconds() * SPEEDUP / 3600.0


def due_iso(start_iso: str, sla_hours: float) -> str:
    """Real timestamp at which `sla_hours` demo-clock hours have elapsed."""
    return iso(parse(start_iso) + timedelta(seconds=sla_hours * 3600.0 / SPEEDUP))
