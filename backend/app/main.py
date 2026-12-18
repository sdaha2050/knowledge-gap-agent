"""FastAPI entrypoint: /api/* routes + the built React SPA from backend/static.

Run locally:   uvicorn app.main:app --reload --port 8000
On Render:     uvicorn app.main:app --host 0.0.0.0 --port $PORT
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .api import router
from .simulator import simulator

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("SIM_AUTOSTART", "1") != "0":
        simulator.start(float(os.getenv("SIM_INTERVAL_SEC", "3")))
    yield
    simulator.stop()


app = FastAPI(title="Knowledge Gap Agent", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)


if STATIC_DIR.is_dir():
    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404)
        candidate = (STATIC_DIR / full_path).resolve()
        if full_path and candidate.is_file() and STATIC_DIR in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")
else:
    @app.get("/", include_in_schema=False)
    async def root():
        return JSONResponse({"service": "knowledge-gap-agent", "docs": "/docs", "health": "/api/health"})


if __name__ == "__main__":  # python -m app.main
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
