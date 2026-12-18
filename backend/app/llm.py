"""Optional Claude integration.

The demo runs fully offline. Only if ANTHROPIC_API_KEY is set AND the
`anthropic` package is importable do agents call Claude; any error falls
back to the deterministic path silently.
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Optional

log = logging.getLogger("kga.llm")

try:  # optional dependency
    import anthropic  # type: ignore
except Exception:  # pragma: no cover - depends on environment
    anthropic = None  # type: ignore

MODEL = os.getenv("LLM_MODEL", "claude-haiku-4-5")
_client = None


def llm_enabled() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY")) and anthropic is not None


def _get_client():
    global _client
    if _client is None and llm_enabled():
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    return _client


def _complete_sync(system: str, prompt: str, max_tokens: int) -> Optional[str]:
    client = _get_client()
    if client is None:
        return None
    msg = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    )
    parts = [getattr(b, "text", "") for b in msg.content]
    text = "".join(parts).strip()
    return text or None


async def complete(system: str, prompt: str, max_tokens: int = 400) -> Optional[str]:
    """Return Claude's text or None (disabled / error / timeout)."""
    if not llm_enabled():
        return None
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_complete_sync, system, prompt, max_tokens), timeout=20
        )
    except Exception as exc:  # network, auth, timeout...
        log.warning("LLM call failed, using deterministic fallback: %s", exc)
        return None
