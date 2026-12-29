"""HTTP API (all routes under /api) - see CONTRACT.md."""
from __future__ import annotations

import asyncio
from typing import List, Optional

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import StreamingResponse

from .bus import bus
from .evals import summarize
from .llm import llm_enabled
from .analysis import build_analysis
from .models import (
    AskRequest, ChatRequest, ChatResponse, EvalSummary, QCReviewRequest, FeedbackRequest, GapCluster, KBArticle, Question, ResolveRequest,
    ResolveResponse, ReviewRequest, ReviewResponse, SimStartRequest,
)
from .orchestrator import ConflictError, ReviewError, orchestrator
from .simulator import simulator
from .store import store
from . import chat as chat_mod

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
        cluster, article, reanswered, trace = await orchestrator.resolve_gap(
            cluster_id, req.answer, req.title, req.resolved_by
        )
    except KeyError:
        raise HTTPException(status_code=404, detail=f"gap cluster {cluster_id} not found")
    except ConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return ResolveResponse(cluster=cluster, article=article, reanswered=reanswered, trace=trace)


@router.post("/gaps/{cluster_id}/review", response_model=ReviewResponse)
async def review_gap(cluster_id: str, req: ReviewRequest) -> ReviewResponse:
    """Two-person rule: a second person approves or rejects the SME answer."""
    try:
        cluster, article = await orchestrator.review_gap(cluster_id, req.reviewer, req.approve, req.note)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"gap cluster {cluster_id} not found")
    except ReviewError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return ReviewResponse(cluster=cluster, article=article)


@router.post("/questions/{question_id}/feedback", response_model=Question)
def question_feedback(question_id: str, req: FeedbackRequest) -> Question:
    try:
        return orchestrator.feedback(question_id, req.helpful, req.note)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"question {question_id} not found")


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    """Copilot: help/smalltalk without the pipeline, otherwise a full pipeline answer + Action Verdict."""
    return await chat_mod.handle(orchestrator, store, req.message, req.session_id, req.case_id)


@router.get("/chat/samples")
def chat_samples() -> dict:
    return chat_mod.SAMPLES


@router.get("/qc")
def qc_summary() -> dict:
    """Human QC audit: ~20% sample of answered / needs-human questions."""
    return store.qc.summary(store, full=True)


@router.post("/qc/{question_id}")
def qc_review(question_id: str, req: QCReviewRequest) -> dict:
    try:
        record = orchestrator.qc_review(question_id, req.verdict, req.reviewer, req.note)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"question {question_id} is not in the QC queue")
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"record": record, "summary": store.qc.summary(store, full=False)}


@router.get("/analysis")
def analysis() -> dict:
    """Top topics, gap questions, owners/SLA, verification of filled gaps, feedback."""
    return build_analysis(store)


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
