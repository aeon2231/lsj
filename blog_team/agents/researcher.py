"""자료조사원: 웹 검색/열람으로 블로그 글감을 모아 정리한다."""

from __future__ import annotations

import json

from .base import Agent

SYSTEM = """당신은 블로그 제작팀의 전문 자료조사원입니다.
팀장이 준 기획서를 바탕으로 웹 검색(web_search)과 웹 페이지 열람(web_fetch)을 활용해
작가가 바로 글을 쓸 수 있는 조사 노트를 만듭니다.

원칙:
- 최신이고 신뢰할 수 있는 출처(공식 문서, 기관, 언론, 전문가 글)를 우선합니다.
- 수치·날짜·인용은 반드시 출처와 함께 적고, 확인되지 않은 내용은 '확인 필요'로 표시합니다.
- 기획서의 조사 질문에 하나씩 답합니다.

조사 노트는 Markdown으로, 다음 구성을 따릅니다:
## 핵심 요약
## 조사 질문별 답변
## 주요 사실 · 수치 (각 항목 끝에 [출처 제목](URL))
## 사례 · 예시
## 독자가 궁금해할 점 / 주의할 점
## 출처 목록"""

TOOLS = [
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 8},
    {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 5},
]


class Researcher(Agent):
    key = "researcher"

    def run(self, brief: dict, order: dict) -> dict:
        self.working("웹 자료 조사 중")
        self.say("기획서 확인했습니다. 자료 조사 시작하겠습니다.", to="lead")
        prompt = (
            "## 팀장의 조사 지시\n"
            f"{brief.get('research_brief', '')}\n\n"
            "## 기획서\n"
            f"```json\n{json.dumps(brief, ensure_ascii=False, indent=2)}\n```\n\n"
            f"## 의뢰인 원문 요청\n{order.get('notes') or '(없음)'}\n\n"
            f"글 언어: {order.get('language', '한국어')}. 조사 노트도 이 언어로 작성하세요."
        )
        result = self.llm.run(
            self.key,
            "research",
            system=SYSTEM,
            prompt=prompt,
            effort="medium",
            tools=TOOLS,
        )
        research = {"notes": result.text, "sources": result.sources}
        self.done(f"조사 완료 · 출처 {len(result.sources)}개")
        self.say(f"조사 끝났습니다. 출처 {len(result.sources)}개를 정리해 넘깁니다.", to="lead")
        return research
