"""작가: 기획서와 조사 노트로 블로그 원고를 쓰고, 팀장 피드백으로 고친다."""

from __future__ import annotations

import json

from .base import Agent

SYSTEM = """당신은 블로그 제작팀의 전문 작가입니다.
팀장의 기획서와 자료조사원의 조사 노트만을 근거로, 독자가 끝까지 읽고 싶은 블로그 글을 씁니다.

원칙:
- 첫 줄은 `# 제목` 한 줄입니다. 그 다음 도입부로 독자의 관심을 끌고, `##` 소제목으로 구성합니다.
- 기획서의 독자·톤·분량·키워드를 지키고, 키워드는 자연스럽게 녹입니다.
- 사실·수치는 조사 노트에 있는 것만 쓰고, 본문에 출처 링크를 [텍스트](URL) 형식으로 답니다.
- 짧은 문단, 필요한 곳에만 목록을 씁니다. 마지막에 요약/행동 제안 후 `## 참고 자료` 목록을 둡니다.
- 원고(Markdown) 외의 설명이나 인사말은 출력하지 않습니다."""


class Writer(Agent):
    key = "writer"

    def write(self, brief: dict, research: dict, order: dict) -> str:
        self.working("초고 집필 중")
        self.say("지시 받았습니다. 초고 작성 들어갑니다.", to="lead")
        prompt = (
            "## 팀장의 집필 지시\n"
            f"{brief.get('writing_brief', '')}\n\n"
            "## 기획서\n"
            f"```json\n{json.dumps(brief, ensure_ascii=False, indent=2)}\n```\n\n"
            f"## 조사 노트\n{research['notes']}\n\n"
            f"## 확인된 출처\n{_sources(research)}\n\n"
            f"글 언어: {order.get('language', '한국어')}"
        )
        draft = self.llm.run(
            self.key, "write", system=SYSTEM, prompt=prompt, effort="high", max_tokens=64000
        ).text
        self.done(f"초고 완료 · {len(draft):,}자")
        self.say(f"초고 완성했습니다 ({len(draft):,}자). 검토 부탁드립니다.", to="lead")
        return draft

    def revise(self, draft: str, review: dict, research: dict, round_no: int) -> str:
        self.working(f"{round_no}차 수정 중")
        prompt = (
            "팀장의 검토 의견을 반영해 원고를 고쳐 주세요. 고친 원고 전체를 다시 출력합니다.\n\n"
            f"## 수정 지시\n{review.get('revision_instructions', '')}\n\n"
            "## 지적 사항\n" + "\n".join(f"- {x}" for x in review.get("issues", [])) + "\n\n"
            f"## 현재 원고\n{draft}\n\n"
            f"## 조사 노트 (사실 확인용)\n{research['notes']}\n\n"
            f"## 확인된 출처\n{_sources(research)}"
        )
        new = self.llm.run(
            self.key, "revise", system=SYSTEM, prompt=prompt, effort="high", max_tokens=64000
        ).text
        self.done(f"{round_no}차 수정 완료")
        self.say(f"{round_no}차 수정본 올렸습니다.", to="lead")
        return new


def _sources(research: dict) -> str:
    return "\n".join(f"- [{s['title']}]({s['url']})" for s in research["sources"]) or "(없음)"
