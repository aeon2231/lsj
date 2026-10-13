"""데모 모드: Claude API를 부르지 않고 팀의 작업 흐름을 그럴듯하게 재현한다.

대시보드 동작과 Notion 연동을 비용 없이 확인하는 용도다. 결과물 내용은 예시 텍스트다.
"""

from __future__ import annotations

import os
import random
import time

from .jobs import Job
from .llm import LLMResult, _DeltaBuffer

SPEED = float(os.getenv("BLOG_TEAM_DEMO_SPEED", "1"))  # 1보다 크면 더 빠르게


class DemoLLM:
    def __init__(self, job: Job):
        self.job = job

    def run(self, agent: str, purpose: str, *, stream_text: bool = True, **_) -> LLMResult:
        job = self.job
        job.emit("llm_start", agent, purpose=purpose)
        thinking, text, data, sources, searches = getattr(self, f"_{purpose}")()

        self._stream(agent, "thinking_delta", thinking, 0.012)
        for query, found in searches:
            self._sleep(0.6)
            job.emit("search", agent, query=query)
            for s in found:
                self._sleep(0.25)
                job.emit("source", agent, **s)
        if stream_text:
            self._stream(agent, "text_delta", text, 0.004)
        else:
            self._sleep(0.8)
        job.add_usage(agent, random.randint(1500, 4000), max(200, len(text) // 2))
        return LLMResult(text=text, data=data, sources=sources)

    # --- 시뮬레이션 helper ------------------------------------------------------
    def _sleep(self, sec: float) -> None:
        end = time.monotonic() + sec / SPEED
        while time.monotonic() < end:
            self.job.check_cancel()
            time.sleep(0.05)

    def _stream(self, agent: str, type: str, text: str, per_char: float) -> None:
        buf = _DeltaBuffer(self.job, agent, type)
        for i in range(0, len(text), 6):
            self.job.check_cancel()
            buf.add(text[i : i + 6])
            time.sleep(per_char * 6 / SPEED)
        buf.flush()

    @property
    def topic(self) -> str:
        return self.job.order.get("topic", "주제")

    # --- 목적별 예시 결과 --------------------------------------------------------
    def _plan(self):
        t, o = self.topic, self.job.order
        keywords = [k.strip() for k in (o.get("keywords") or "").split(",") if k.strip()] or [t]
        brief = {
            "working_title": f"{t}, 처음부터 제대로 이해하기",
            "angle": "입문자가 바로 써먹을 수 있는 실전 위주 가이드",
            "target_reader": o.get("audience") or "주제를 처음 접하는 일반 독자",
            "tone": o.get("tone") or "친근하고 명료한 설명체",
            "length": o.get("length") or "약 2,000자",
            "keywords": keywords,
            "outline": [
                {"heading": f"{t}란 무엇인가", "points": ["정의", "왜 지금 주목받는가"]},
                {"heading": "핵심 개념 3가지", "points": ["개념 A", "개념 B", "개념 C"]},
                {"heading": "실제 활용 사례", "points": ["사례 1", "사례 2"]},
                {"heading": "시작하는 방법", "points": ["준비물", "단계별 가이드"]},
            ],
            "research_questions": [
                f"{t}의 정확한 정의와 최근 동향은?",
                f"{t} 관련 신뢰할 만한 통계는?",
                "입문자가 흔히 하는 실수는?",
            ],
            "research_brief": f"「{t}」의 정의, 최근 동향, 통계, 활용 사례를 조사해 주세요. "
            "수치는 출처 필수, 최근 1년 자료 우선입니다.",
            "writing_brief": f"기획서 목차대로 「{t}」 입문 가이드를 써 주세요. "
            "도입부는 독자의 고민으로 시작하고, 마지막에 행동 제안을 넣어 주세요.",
            "acceptance_criteria": ["목차 준수", "수치마다 출처", "키워드 자연스러운 반영"],
        }
        thinking = (
            f"의뢰 주제는 「{t}」. 독자는 {brief['target_reader']}. "
            "입문자 관점에서 정의 → 개념 → 사례 → 실행 순서가 가장 이해하기 쉽겠다. "
            "조사원에게는 최신 통계와 사례를, 작가에게는 실전 위주 톤을 지시하자."
        )
        return thinking, "", brief, [], []

    def _research(self):
        t = self.topic
        sources = [
            {"title": f"[데모] {t} 개요 — 공식 문서", "url": "https://example.com/demo/overview"},
            {"title": f"[데모] {t} 2026 동향 리포트", "url": "https://example.com/demo/report-2026"},
            {"title": f"[데모] {t} 입문자 가이드", "url": "https://example.com/demo/guide"},
            {"title": f"[데모] {t} 활용 사례 모음", "url": "https://example.com/demo/cases"},
        ]
        searches = [
            (f"{t} 정의", sources[:1]),
            (f"{t} 2026 통계 동향", sources[1:2]),
            (f"{t} 입문 가이드 사례", sources[2:]),
        ]
        notes = f"""## 핵심 요약
- 「{t}」는 최근 빠르게 관심이 커지는 분야로, 입문 장벽이 낮아지고 있다. [{sources[0]['title']}]({sources[0]['url']})
- 2026년 기준 관련 검색량과 도입 사례가 전년 대비 크게 늘었다(데모 수치). [{sources[1]['title']}]({sources[1]['url']})

## 조사 질문별 답변
1. **정의와 동향**: 핵심 개념은 세 가지로 정리된다. 최근에는 개인 사용자 중심으로 확산.
2. **통계**: 도입률 약 42%(데모 수치, 확인 필요).
3. **흔한 실수**: 목표 없이 도구부터 고르는 것. [{sources[2]['title']}]({sources[2]['url']})

## 사례 · 예시
- 소규모 팀이 업무 시간을 30% 줄인 사례(데모). [{sources[3]['title']}]({sources[3]['url']})

## 출처 목록
""" + "\n".join(f"- [{s['title']}]({s['url']})" for s in sources)
        thinking = "기획서의 조사 질문 세 가지를 순서대로 검색한다. 공식 문서와 최근 리포트를 우선 확인."
        return thinking, notes, None, sources, searches

    def _article(self, revised: bool) -> str:
        t = self.topic
        brief = self.job.artifacts.get("brief", {})
        sources = self.job.artifacts.get("research", {}).get("sources", [])
        title = brief.get("working_title", t)
        body = [f"# {title}", ""]
        body.append(
            f"「{t}」, 요즘 자주 들리지만 막상 설명하려면 막막하지 않으신가요? "
            "이 글에서는 꼭 필요한 개념만 골라 바로 써먹을 수 있게 정리했습니다."
        )
        for sec in brief.get("outline", []):
            body += ["", f"## {sec['heading']}", ""]
            body.append(
                f"{sec['heading']}에서는 " + ", ".join(sec["points"]) + "을(를) 차례로 살펴봅니다. "
                "핵심은 복잡한 이론보다 지금 바로 적용할 수 있는 한 가지를 찾는 것입니다."
            )
            body += [f"- **{p}**: 입문자가 가장 먼저 이해해야 할 부분입니다." for p in sec["points"]]
        if revised:
            body += ["", "> 팁: 처음부터 완벽하게 하려 하기보다, 작게 시작해 꾸준히 개선하세요."]
        body += ["", "## 마무리", "", f"오늘 정리한 내용으로 「{t}」의 첫걸음을 떼 보세요."]
        body += ["", "## 참고 자료", ""] + [f"- [{s['title']}]({s['url']})" for s in sources]
        return "\n".join(body)

    def _write(self):
        return "기획서 목차와 조사 노트를 대조하며 도입부 훅을 정한다.", self._article(False), None, [], []

    def _revise(self):
        return "팀장 지적 사항: 실천 팁 보강. 인용 블록으로 팁을 추가한다.", self._article(True), None, [], []

    def _review(self):
        first = len(self.job.artifacts.get("reviews", [])) == 0 and int(
            self.job.order.get("max_revisions", 1)
        ) > 0
        data = {
            "approved": not first,
            "score": 7 if first else 9,
            "summary": "구성은 좋지만 실천 팁이 부족합니다." if first else "기준을 모두 충족합니다.",
            "strengths": ["목차를 충실히 따름", "출처 표기가 명확함"],
            "issues": ["독자가 바로 해볼 수 있는 실천 팁 부족"] if first else [],
            "revision_instructions": "본문 후반에 바로 따라 할 수 있는 팁을 인용 블록으로 추가하세요."
            if first
            else "",
        }
        return "합격 기준 대비 원고를 점검한다: 목차, 출처, 키워드, 가독성.", "", data, [], []

    def _notion_meta(self):
        data = {"tags": [self.topic, "입문", "가이드"], "summary": f"{self.topic} 입문자를 위한 핵심 정리."}
        return "", "", data, [], []

    def _report(self):
        r = self.job.artifacts.get("reviews", [{}])[-1]
        n = self.job.artifacts.get("notion", {})
        text = (
            f"안녕하세요, 의뢰하신 「{self.topic}」 블로그 글 납품드립니다.\n"
            f"- 최종 제목: {n.get('title')}\n"
            f"- 조사 출처 {len(self.job.artifacts.get('research', {}).get('sources', []))}개, "
            f"검토 점수 {r.get('score')}/10\n"
            f"- 저장 위치: {n.get('notion_url') or n.get('local_path')}\n"
            "(데모 모드 결과물입니다. 실제 의뢰는 데모 모드를 끄고 진행하세요.)"
        )
        return "", text, None, [], []
