"""팀장: 외주를 접수해 기획하고, 팀원에게 일을 나눠 주고, 원고를 검토해 납품한다."""

from __future__ import annotations

import json

from .base import Agent
from .notion_publisher import NotionPublisher
from .researcher import Researcher
from .writer import Writer

SYSTEM = """당신은 블로그 콘텐츠 제작팀의 팀장입니다. 팀원은 자료조사원, 작가, 노션 담당 세 명입니다.
외부 의뢰인에게 블로그 글 제작 외주를 받아, 기획하고 팀원에게 명확히 지시하며,
결과물을 엄격하게 검토해 의뢰인이 만족할 품질로 납품하는 것이 당신의 책임입니다.
지시는 구체적이고 실행 가능하게, 검토는 의뢰서와 기획서 기준으로 공정하게 합니다."""

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "working_title": {"type": "string"},
        "angle": {"type": "string", "description": "이 글만의 관점/차별점"},
        "target_reader": {"type": "string"},
        "tone": {"type": "string"},
        "length": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "outline": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "heading": {"type": "string"},
                    "points": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["heading", "points"],
                "additionalProperties": False,
            },
        },
        "research_questions": {"type": "array", "items": {"type": "string"}},
        "research_brief": {"type": "string", "description": "자료조사원에게 보내는 지시 메시지"},
        "writing_brief": {"type": "string", "description": "작가에게 보내는 지시 메시지"},
        "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "working_title", "angle", "target_reader", "tone", "length", "keywords", "outline",
        "research_questions", "research_brief", "writing_brief", "acceptance_criteria",
    ],
    "additionalProperties": False,
}

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "approved": {"type": "boolean"},
        "score": {"type": "integer", "description": "1~10점"},
        "summary": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "issues": {"type": "array", "items": {"type": "string"}},
        "revision_instructions": {"type": "string"},
    },
    "required": ["approved", "score", "summary", "strengths", "issues", "revision_instructions"],
    "additionalProperties": False,
}


class TeamLead(Agent):
    key = "lead"

    def __init__(self, job, llm):
        super().__init__(job, llm)
        self.researcher = Researcher(job, llm)
        self.writer = Writer(job, llm)
        self.notion = NotionPublisher(job, llm)

    # --- 전체 진행 ------------------------------------------------------------
    def run(self) -> None:
        job, order = self.job, self.job.order
        job.set_stage("접수")
        self.working("의뢰서 검토 중")
        self.say(f"외주 접수했습니다. 주제: 「{order['topic']}」. 기획부터 들어가겠습니다.", to="client")

        job.check_cancel()
        job.set_stage("기획")
        brief = self.plan(order)
        job.set_artifact("brief", brief)
        self.say(brief["research_brief"], to="researcher")
        self.working("자료조사 진행 감독 중")

        job.check_cancel()
        job.set_stage("자료조사")
        research = self.researcher.run(brief, order)
        job.set_artifact("research", research)

        job.check_cancel()
        self.say(brief["writing_brief"], to="writer")
        self.working("집필 진행 감독 중")
        job.set_stage("집필")
        draft = self.writer.write(brief, research, order)
        drafts = [{"round": 0, "markdown": draft}]
        job.set_artifact("drafts", drafts)

        reviews: list = []
        max_revisions = int(order.get("max_revisions", 1))
        while True:
            job.check_cancel()
            job.set_stage("검토")
            review = self.review(order, brief, research, draft, len(reviews) + 1)
            reviews.append(review)
            job.set_artifact("reviews", reviews)
            if review["approved"] or len(reviews) > max_revisions:
                verdict = "승인" if review["approved"] else "수정 한도 도달로 최종본 확정"
                self.say(f"검토 {review['score']}/10점 — {verdict}. {review['summary']}", to="writer")
                break
            self.say(
                f"검토 {review['score']}/10점 — 수정 요청합니다.\n{review['revision_instructions']}",
                to="writer",
            )
            job.check_cancel()
            job.set_stage("집필")
            self.working("수정 진행 감독 중")
            draft = self.writer.revise(draft, review, research, len(reviews))
            drafts.append({"round": len(reviews), "markdown": draft})
            job.set_artifact("drafts", drafts)

        job.check_cancel()
        job.set_stage("노션 저장")
        title = _title(draft) or brief["working_title"]
        self.say("최종본 확정됐습니다. Notion에 저장해 주세요.", to="notion")
        self.working("노션 저장 확인 중")
        saved = self.notion.publish(title, draft)
        job.set_artifact("notion", saved)

        job.set_stage("납품")
        self.working("납품 보고서 작성 중")
        report = self.report(order, brief, reviews, saved, research)
        job.result = {
            "title": title,
            "report": report,
            "score": reviews[-1]["score"],
            "rounds": len(reviews),
            "notion_url": saved.get("notion_url"),
            "local_path": saved.get("local_path"),
            "chars": len(draft),
        }
        job.set_artifact("final", {"title": title, "markdown": draft})
        self.say(report, to="client")
        self.done("납품 완료")

    # --- 팀장 업무 ------------------------------------------------------------
    def plan(self, order: dict) -> dict:
        self.working("기획서 작성 중")
        prompt = (
            "다음 외주 의뢰서를 보고 블로그 글 기획서를 작성하세요.\n"
            "research_brief / writing_brief 는 각 팀원에게 그대로 전달되는 지시 메시지입니다.\n\n"
            f"```json\n{json.dumps(order, ensure_ascii=False, indent=2)}\n```"
        )
        brief = self.llm.run(
            self.key, "plan", system=SYSTEM, prompt=prompt, effort="medium",
            schema=PLAN_SCHEMA, stream_text=False,
        ).data
        self.say(
            f"기획 완료: 「{brief['working_title']}」 · 소제목 {len(brief['outline'])}개 · "
            f"조사 질문 {len(brief['research_questions'])}개",
            to="client",
        )
        return brief

    def review(self, order, brief, research, draft, round_no: int) -> dict:
        self.working(f"{round_no}차 원고 검토 중")
        prompt = (
            f"작가가 제출한 {round_no}차 원고를 검토하세요.\n"
            "의뢰서·기획서의 합격 기준, 사실 정확성(조사 노트 대비), 구성, 가독성, 키워드 반영을 봅니다.\n"
            "8점 이상이고 치명적인 문제가 없으면 approved=true. 아니면 작가가 바로 고칠 수 있는 "
            "구체적인 revision_instructions를 쓰세요.\n\n"
            f"## 의뢰서\n```json\n{json.dumps(order, ensure_ascii=False)}\n```\n\n"
            f"## 기획서\n```json\n{json.dumps(brief, ensure_ascii=False)}\n```\n\n"
            f"## 조사 노트\n{research['notes']}\n\n"
            f"## 원고\n{draft}"
        )
        return self.llm.run(
            self.key, "review", system=SYSTEM, prompt=prompt, effort="medium",
            schema=REVIEW_SCHEMA, stream_text=False,
        ).data

    def report(self, order, brief, reviews, saved, research) -> str:
        prompt = (
            "의뢰인에게 보낼 짧은 납품 보고 메시지를 쓰세요 (5~8줄, 인사 포함, Markdown 목록 허용).\n"
            "포함: 최종 제목, 글의 관점, 조사 출처 수, 검토 점수와 수정 횟수, 저장 위치, 활용 팁 한 가지.\n\n"
            f"주제: {order['topic']}\n"
            f"최종 제목: {saved['title']}\n관점: {brief['angle']}\n"
            f"출처 수: {len(research['sources'])}\n"
            f"검토: {[(r['score'], r['approved']) for r in reviews]} (수정 {len(reviews) - 1}회)\n"
            f"저장 위치: {saved.get('notion_url') or saved['local_path']}\n"
            f"태그: {', '.join(saved['tags'])}"
        )
        return self.llm.run(
            self.key, "report", system=SYSTEM, prompt=prompt, effort="low", max_tokens=4000,
            stream_text=False,
        ).text


def _title(markdown: str) -> str | None:
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return None
