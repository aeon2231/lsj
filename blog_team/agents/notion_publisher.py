"""노션 담당: 최종 원고에 태그·요약을 붙여 Notion 페이지로 저장한다."""

from __future__ import annotations

import re
import time

from .. import config
from ..notion import NotionClient
from .base import Agent

SYSTEM = """당신은 블로그 제작팀의 노션 담당입니다.
완성된 블로그 원고를 Notion에 보관하기 위해 검색·분류에 쓸 메타데이터를 만듭니다.
태그는 3~5개의 짧은 명사, 요약은 2문장 이내로 작성합니다."""

META_SCHEMA = {
    "type": "object",
    "properties": {
        "tags": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
    },
    "required": ["tags", "summary"],
    "additionalProperties": False,
}


class NotionPublisher(Agent):
    key = "notion"

    def publish(self, title: str, markdown: str) -> dict:
        self.working("메타데이터(태그·요약) 작성 중")
        meta = self.llm.run(
            self.key,
            "notion_meta",
            system=SYSTEM,
            prompt=f"제목: {title}\n\n원고:\n{markdown}",
            effort="low",
            schema=META_SCHEMA,
            max_tokens=4000,
            stream_text=False,
        ).data
        tags, summary = meta["tags"][:5], meta["summary"]
        self.job.emit("log", self.key, text=f"태그: {', '.join(tags)}")

        local = self._save_local(title, markdown)
        result = {"title": title, "tags": tags, "summary": summary, "local_path": local}

        if not config.notion_configured():
            self.done("로컬 파일로 저장 (Notion 미설정)")
            self.say(
                "Notion 설정(NOTION_TOKEN, 저장 위치)이 없어 원고를 로컬 파일로 저장했습니다: "
                f"{local}",
                to="lead",
            )
            return result

        self.working("Notion 페이지 생성 중")
        page_title = f"[데모] {title}" if self.job.demo else title
        body = _strip_title(markdown)
        page = NotionClient(config.notion_token()).create_post(page_title, body, tags, summary)
        result.update(notion_url=page["url"], notion_id=page["id"], blocks=page["blocks"])
        self.done("Notion 저장 완료")
        self.say(f"Notion에 저장했습니다 (블록 {page['blocks']}개): {page['url']}", to="lead")
        return result

    def _save_local(self, title: str, markdown: str) -> str:
        config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^\w가-힣]+", "-", title).strip("-")[:60] or "post"
        path = config.OUTPUT_DIR / f"{time.strftime('%Y%m%d-%H%M')}-{slug}.md"
        path.write_text(markdown, encoding="utf-8")
        return str(path.relative_to(config.ROOT))


def _strip_title(markdown: str) -> str:
    """페이지 제목과 겹치는 첫 줄 `# 제목`을 뺀다."""
    lines = markdown.lstrip().splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    return "\n".join(lines).strip()
