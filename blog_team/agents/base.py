from __future__ import annotations

from ..jobs import Job


class Agent:
    key = ""

    def __init__(self, job: Job, llm):
        self.job = job
        self.llm = llm

    def working(self, task: str) -> None:
        self.job.set_agent(self.key, "working", task)

    def done(self, task: str) -> None:
        self.job.set_agent(self.key, "done", task)

    def say(self, text: str, to: str | None = None) -> None:
        self.job.say(self.key, text, to=to)
