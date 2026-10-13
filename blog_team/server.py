"""대시보드 웹 서버 (FastAPI). 외주 접수 · 진행 상황 실시간 스트리밍(SSE) · 결과 조회."""

from __future__ import annotations

import asyncio
import json

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .jobs import AGENTS, STAGES, JobManager

app = FastAPI(title="블로그 제작팀")
manager = JobManager()
STATIC = config.ROOT / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class Order(BaseModel):
    topic: str = Field(min_length=1, max_length=300)
    audience: str = ""
    tone: str = ""
    length: str = ""
    keywords: str = ""
    language: str = "한국어"
    notes: str = Field("", max_length=5000)
    max_revisions: int = Field(1, ge=0, le=3)
    demo: bool = False


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/status")
def status():
    return {**config.status(), "agents": AGENTS, "stages": STAGES}


@app.get("/api/jobs")
def list_jobs():
    return manager.list()


@app.post("/api/jobs")
def create_job(order: Order):
    data = order.model_dump()
    demo = data.pop("demo")
    data["topic"] = data["topic"].strip()
    job = manager.create(data, demo=demo)
    return job.summary()


def _job(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "작업을 찾을 수 없습니다.")
    return job


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    return _job(job_id).snapshot()


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    job = _job(job_id)
    job.cancel_requested = True
    return {"ok": True}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    if not manager.delete(job_id):
        raise HTTPException(400, "진행 중이거나 없는 작업입니다.")
    return {"ok": True}


@app.get("/api/jobs/{job_id}/events")
async def stream_events(job_id: str, request: Request, since: int = 0):
    job = _job(job_id)

    async def gen():
        seq = since
        while True:
            if await request.is_disconnected():
                return
            events = job.events_since(seq)
            for ev in events:
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            seq += len(events)
            if not events:
                if job.status not in ("queued", "running"):
                    yield "event: end\ndata: {}\n\n"
                    return
                yield ": keep-alive\n\n"
                await asyncio.sleep(0.25)

    return StreamingResponse(
        gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )
