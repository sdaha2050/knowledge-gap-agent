"""HTTP API (all routes under /api) - see CONTRACT.md."""
from __future__ import annotations

import asyncio
from typing import List, Optional

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import StreamingResponse

from .bus import bus
from .evals import summarize
from .llm import llm_enabled
from .models import (
    AskRequest, EvalSummary, GapCluster, KBArticle, Question, ResolveRequest,
    ResolveResponse, SimStartRequest,
)
from .orchestrator import orchestrator
from .simulator import simulator
from .store import store

router = APIRouter(prefix="/api")
KEEPALIVE_SEC = 15


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "llm": llm_enabled()}


@router.get("/questions", response_model=List[Question])
def list_questions(limit: int = 50) -> List[Question]:
    return store.list_questions(limit)


@router.post("/questions", response_model=Question)
async def ask(req: AskRequest) -> Question:
    return await orchestrator.ask(req.text, req.investigator, req.case_id)


@router.get("/gaps", response_model=List[GapCluster])
def list_gaps() -> List[GapCluster]:
    return store.list_gaps()


@router.post("/gaps/{cluster_id}/resolve", response_model=ResolveResponse)
async def resolve_gap(cluster_id: str, req: ResolveRequest) -> ResolveResponse:
    try:
        cluster, article, reanswered = await orchestrator.resolve_gap(cluster_id, req.answer, req.title)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"gap cluster {cluster_id} not found")
    return ResolveResponse(cluster=cluster, article=article, reanswered=reanswered)


@router.get("/kb", response_model=List[KBArticle])
def list_kb() -> List[KBArticle]:
    return store.kb


@router.get("/evals", response_model=EvalSummary)
def evals() -> EvalSummary:
    return summarize(store.questions.values())


@router.post("/simulator/start")
async def sim_start(req: Optional[SimStartRequest] = Body(default=None)) -> dict:
    return simulator.start(req.interval_sec if req and req.interval_sec else None)


@router.post("/simulator/stop")
async def sim_stop() -> dict:
    return simulator.stop()


@router.get("/simulator/status")
def sim_status() -> dict:
    return simulator.status()


@router.post("/reset")
async def reset() -> dict:
    store.reset()
    simulator.reset()
    bus.publish("evals", summarize(store.questions.values()))
    return {"status": "ok", "kb_size": len(store.kb), "simulator": simulator.status()}


@router.get("/stream")
async def stream(request: Request) -> StreamingResponse:
    queue = bus.subscribe()

    async def gen():
        try:
            yield ": connected\n\n"
            # Send a snapshot of metrics so a fresh client has numbers immediately.
            yield f"event: evals\ndata: {summarize(store.questions.values()).model_dump_json()}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_SEC)
                    yield msg
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )
