"""에이전트가 Claude를 호출하는 공통 계층.

- ClaudeLLM: 실제 Claude API (스트리밍 · 적응형 사고 · 서버 측 거절 폴백 · 웹 검색 pause_turn 처리)
- DemoLLM: API 키 없이 대시보드 흐름을 확인하는 시뮬레이션
둘 다 진행 상황(생각/원고 조각/검색어/출처/토큰)을 job 이벤트로 실시간 전송한다.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from . import config
from .jobs import Job

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_CONTINUATIONS = 5


class AgentError(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str
    data: dict | None = None
    sources: list = field(default_factory=list)


class _DeltaBuffer:
    """토큰 조각을 모아 적당한 크기로 대시보드에 보낸다."""

    def __init__(self, job: Job, agent: str, type: str):
        self.job, self.agent, self.type = job, agent, type
        self.buf: list[str] = []
        self.size = 0
        self.last = time.monotonic()

    def add(self, text: str) -> None:
        self.buf.append(text)
        self.size += len(text)
        if self.size >= 120 or time.monotonic() - self.last > 0.15:
            self.flush()

    def flush(self) -> None:
        if self.buf:
            self.job.emit(self.type, self.agent, text="".join(self.buf))
            self.buf, self.size = [], 0
        self.last = time.monotonic()


def _add_source(sources: list, url: str | None, title: str | None) -> bool:
    if not url or any(s["url"] == url for s in sources):
        return False
    sources.append({"url": url, "title": title or url})
    return True


class ClaudeLLM:
    def __init__(self, job: Job):
        import anthropic

        self.job = job
        self._anthropic = anthropic
        try:
            self.client = anthropic.Anthropic()
        except Exception as e:  # noqa: BLE001 - 자격 증명을 못 찾으면 SDK마다 예외가 다르다
            raise AgentError(
                f"Claude API 클라이언트를 만들지 못했습니다 ({e}). .env 에 ANTHROPIC_API_KEY 를 넣거나 "
                "데모 모드를 켜세요."
            ) from e

    def run(
        self,
        agent: str,
        purpose: str,
        *,
        system: str,
        prompt: str,
        effort: str = "medium",
        schema: dict | None = None,
        tools: list | None = None,
        max_tokens: int = 32000,
        stream_text: bool = True,
    ) -> LLMResult:
        output_config: dict = {"effort": effort}
        if schema:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        messages: list = [{"role": "user", "content": prompt}]
        params = dict(
            model=config.model(),
            max_tokens=max_tokens,
            system=system,
            thinking={"type": "adaptive", "display": "summarized"},
            output_config=output_config,
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        if tools:
            params["tools"] = tools

        try:
            return self._run(agent, purpose, messages, params, schema, stream_text)
        except TypeError as e:
            if "authentication" not in str(e):
                raise
            raise AgentError(
                "Claude API 키가 설정되지 않았습니다 — .env 에 ANTHROPIC_API_KEY 를 넣거나 "
                "'데모 모드'를 켜세요."
            ) from e
        except self._anthropic.AuthenticationError as e:
            raise AgentError(
                "Claude API 인증 실패 — .env 의 ANTHROPIC_API_KEY 를 확인하세요. "
                "(키 없이 흐름만 보려면 '데모 모드'를 켜세요)"
            ) from e
        except self._anthropic.RateLimitError as e:
            raise AgentError("Claude API 사용량 한도에 걸렸습니다. 잠시 후 다시 시도하세요.") from e

    def _run(self, agent, purpose, messages, params, schema, stream_text) -> LLMResult:
        job = self.job
        texts: list[str] = []
        sources: list = []
        for _ in range(MAX_CONTINUATIONS + 1):
            thinking_buf = _DeltaBuffer(job, agent, "thinking_delta")
            text_buf = _DeltaBuffer(job, agent, "text_delta")
            job.emit("llm_start", agent, purpose=purpose)
            with self.client.beta.messages.stream(messages=messages, **params) as stream:
                for event in stream:
                    job.check_cancel()
                    if event.type == "thinking":
                        thinking_buf.add(event.thinking)
                    elif event.type == "text":
                        thinking_buf.flush()
                        if stream_text:
                            text_buf.add(event.text)
                    elif event.type == "citation":
                        cit = event.citation
                        if _add_source(sources, getattr(cit, "url", None), getattr(cit, "title", None)):
                            job.emit("source", agent, **sources[-1])
                    elif event.type == "content_block_stop":
                        thinking_buf.flush()
                        text_buf.flush()
                        self._on_block(agent, event.content_block, sources)
                thinking_buf.flush()
                text_buf.flush()
                msg = stream.get_final_message()

            job.add_usage(agent, msg.usage.input_tokens or 0, msg.usage.output_tokens or 0)
            texts.extend(b.text for b in msg.content if b.type == "text")
            if any(b.type == "fallback" for b in msg.content):
                job.emit("log", agent, text=f"안전 정책으로 대체 모델({msg.model})이 응답했습니다.")
            if msg.stop_reason == "pause_turn":
                # 서버 측 웹 검색 루프가 한도에 걸림 → 그대로 이어서 요청하면 재개된다.
                messages = messages + [{"role": "assistant", "content": msg.content}]
                continue
            break
        else:
            raise AgentError("웹 검색이 너무 오래 이어져 중단했습니다.")

        if msg.stop_reason == "refusal":
            details = getattr(msg, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise AgentError(f"모델이 요청을 거절했습니다 (분류: {category or '알 수 없음'}).")
        if msg.stop_reason == "max_tokens":
            raise AgentError("응답이 최대 길이를 넘어 잘렸습니다.")

        text = "".join(texts).strip()
        data = None
        if schema:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                raise AgentError(f"구조화된 응답을 해석하지 못했습니다: {e}") from e
        return LLMResult(text=text, data=data, sources=sources)

    def _on_block(self, agent: str, block, sources: list) -> None:
        if block.type == "server_tool_use":
            args = block.input if isinstance(block.input, dict) else {}
            if block.name == "web_search" and args.get("query"):
                self.job.emit("search", agent, query=args["query"])
            elif block.name == "web_fetch" and args.get("url"):
                self.job.emit("fetch", agent, url=args["url"])
        elif block.type == "web_search_tool_result":
            results = block.content if isinstance(block.content, list) else []
            for r in results:
                if _add_source(sources, getattr(r, "url", None), getattr(r, "title", None)):
                    self.job.emit("source", agent, **sources[-1])


def make_llm(job: Job):
    if job.demo:
        from .demo import DemoLLM

        return DemoLLM(job)
    return ClaudeLLM(job)
