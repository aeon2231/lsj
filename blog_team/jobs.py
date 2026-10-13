"""외주(Job) 상태와 실시간 이벤트 로그.

에이전트들은 `job.emit(...)`으로 이벤트를 남기고, 대시보드는 SSE로 이 로그를 구독한다.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field

from . import config

AGENTS = {
    "lead": {"name": "팀장", "role": "기획 · 지시 · 검토 · 납품"},
    "researcher": {"name": "자료조사원", "role": "웹 검색 · 자료 정리"},
    "writer": {"name": "작가", "role": "블로그 원고 집필 · 수정"},
    "notion": {"name": "노션 담당", "role": "노션 페이지 저장"},
}

STAGES = ["접수", "기획", "자료조사", "집필", "검토", "노션 저장", "납품"]

# 실시간 텍스트 조각은 대시보드에 흘려보내기만 하고 기록에는 남기지 않는다.
TRANSIENT = {"text_delta", "thinking_delta"}


class JobCancelled(Exception):
    pass


@dataclass
class Job:
    order: dict
    demo: bool
    id: str = field(default_factory=lambda: time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4])
    created_at: float = field(default_factory=time.time)
    status: str = "queued"  # queued | running | done | error | cancelled
    stage: str = STAGES[0]
    error: str | None = None
    result: dict | None = None
    artifacts: dict = field(default_factory=dict)
    agents: dict = field(
        default_factory=lambda: {
            k: {"state": "idle", "task": "대기 중", "input_tokens": 0, "output_tokens": 0}
            for k in AGENTS
        }
    )
    events: list = field(default_factory=list)
    cancel_requested: bool = False

    def __post_init__(self):
        self._cond = threading.Condition()

    # --- 이벤트 ---------------------------------------------------------
    def emit(self, type: str, agent: str | None = None, **data) -> None:
        with self._cond:
            self.events.append(
                {"seq": len(self.events), "ts": time.time(), "type": type, "agent": agent, **data}
            )
            self._cond.notify_all()

    def events_since(self, seq: int) -> list:
        with self._cond:
            return self.events[seq:]

    # --- 상태 변경 helper ---------------------------------------------------
    def set_stage(self, stage: str) -> None:
        self.stage = stage
        self.emit("stage", stage=stage, index=STAGES.index(stage))

    def set_agent(self, agent: str, state: str, task: str) -> None:
        self.agents[agent].update(state=state, task=task)
        self.emit("agent_status", agent, state=state, task=task)

    def add_usage(self, agent: str, input_tokens: int, output_tokens: int) -> None:
        a = self.agents[agent]
        a["input_tokens"] += input_tokens
        a["output_tokens"] += output_tokens
        self.emit("usage", agent, input_tokens=a["input_tokens"], output_tokens=a["output_tokens"])

    def say(self, agent: str, text: str, to: str | None = None) -> None:
        """팀 메신저에 메시지를 남긴다 (to가 있으면 업무 지시/보고)."""
        self.emit("message", agent, to=to, text=text)

    def set_artifact(self, key: str, value) -> None:
        self.artifacts[key] = value
        self.emit("artifact", key=key, value=value)

    def check_cancel(self) -> None:
        if self.cancel_requested:
            raise JobCancelled()

    # --- 직렬화 -----------------------------------------------------------
    def summary(self) -> dict:
        return {
            "id": self.id,
            "topic": self.order.get("topic", ""),
            "created_at": self.created_at,
            "status": self.status,
            "stage": self.stage,
            "demo": self.demo,
            "notion_url": (self.result or {}).get("notion_url"),
        }

    def snapshot(self) -> dict:
        return {
            **self.summary(),
            "order": self.order,
            "error": self.error,
            "result": self.result,
            "artifacts": self.artifacts,
            "agents": self.agents,
        }

    def save(self) -> None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            **self.snapshot(),
            "events": [e for e in self.events if e["type"] not in TRANSIENT],
        }
        path = config.DATA_DIR / f"{self.id}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path) -> "Job":
        data = json.loads(path.read_text(encoding="utf-8"))
        job = cls(order=data["order"], demo=data.get("demo", False), id=data["id"])
        job.created_at = data["created_at"]
        job.status = data["status"]
        if job.status in ("queued", "running"):  # 서버가 도중에 꺼졌던 작업
            job.status, job.error = "error", "서버 재시작으로 중단됨"
        job.stage = data["stage"]
        job.error = data.get("error") or job.error
        job.result = data.get("result")
        job.artifacts = data.get("artifacts", {})
        job.agents = data.get("agents", job.agents)
        job.events = [{**e, "seq": i} for i, e in enumerate(data.get("events", []))]
        return job


class JobManager:
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        if config.DATA_DIR.exists():
            for path in sorted(config.DATA_DIR.glob("*.json")):
                try:
                    job = Job.load(path)
                    self.jobs[job.id] = job
                except (OSError, ValueError, KeyError):
                    continue

    def create(self, order: dict, demo: bool) -> Job:
        from .agents.team_lead import TeamLead
        from .llm import make_llm

        job = Job(order=order, demo=demo)
        with self._lock:
            self.jobs[job.id] = job

        def run():
            job.status = "running"
            job.emit("job_status", status="running")
            try:
                TeamLead(job, make_llm(job)).run()
                job.status = "done"
            except JobCancelled:
                job.status = "cancelled"
                job.error = "의뢰인이 작업을 중단했습니다."
                for key, a in job.agents.items():
                    if a["state"] == "working":
                        job.set_agent(key, "idle", "중단됨")
            except Exception as e:  # noqa: BLE001 - 어떤 실패든 대시보드에 보여준다
                job.status = "error"
                job.error = f"{type(e).__name__}: {e}"
                for key, a in job.agents.items():
                    if a["state"] == "working":
                        job.set_agent(key, "error", "오류로 중단")
            job.emit("job_status", status=job.status, error=job.error, result=job.result)
            try:
                job.save()
            except OSError:
                pass

        threading.Thread(target=run, name=f"job-{job.id}", daemon=True).start()
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def list(self) -> list[dict]:
        return [j.summary() for j in sorted(self.jobs.values(), key=lambda j: -j.created_at)]

    def delete(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job or job.status in ("queued", "running"):
            return False
        del self.jobs[job_id]
        (config.DATA_DIR / f"{job_id}.json").unlink(missing_ok=True)
        return True
