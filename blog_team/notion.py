"""Notion REST API 클라이언트와 Markdown → Notion 블록 변환기."""

from __future__ import annotations

import re

import httpx

from . import config

API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"
MAX_TEXT = 1900  # rich_text 하나당 2000자 제한
MAX_CHILDREN = 100  # 요청 하나당 블록 100개 제한


class NotionError(RuntimeError):
    pass


# --- Markdown → Notion ------------------------------------------------------

_INLINE = re.compile(
    r"(\*\*(?P<bold>.+?)\*\*)"
    r"|(`(?P<code>[^`]+)`)"
    r"|(\[(?P<ltext>[^\]]+)\]\((?P<lurl>https?://[^)\s]+)\))"
    r"|((?<![\w*])\*(?P<italic>[^*\n]+)\*(?![\w*]))"
)


def _text(content: str, *, bold=False, italic=False, code=False, url=None) -> list:
    out = []
    for i in range(0, len(content), MAX_TEXT):
        rt = {
            "type": "text",
            "text": {"content": content[i : i + MAX_TEXT]},
            "annotations": {"bold": bold, "italic": italic, "code": code},
        }
        if url:
            rt["text"]["link"] = {"url": url}
        out.append(rt)
    return out


def rich_text(line: str) -> list:
    out, pos = [], 0
    for m in _INLINE.finditer(line):
        if m.start() > pos:
            out += _text(line[pos : m.start()])
        if m.group("bold") is not None:
            out += _text(m.group("bold"), bold=True)
        elif m.group("code") is not None:
            out += _text(m.group("code"), code=True)
        elif m.group("ltext") is not None:
            out += _text(m.group("ltext"), url=m.group("lurl"))
        else:
            out += _text(m.group("italic"), italic=True)
        pos = m.end()
    if pos < len(line):
        out += _text(line[pos:])
    return out


def _block(kind: str, text: str, **extra) -> dict:
    return {"object": "block", "type": kind, kind: {"rich_text": rich_text(text), **extra}}


def markdown_to_blocks(md: str) -> list:
    blocks: list = []
    lines = md.splitlines()
    i = 0
    paragraph: list[str] = []

    def flush_paragraph():
        if paragraph:
            blocks.append(_block("paragraph", " ".join(s.strip() for s in paragraph)))
            paragraph.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush_paragraph()
            lang = stripped[3:].strip() or "plain text"
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            blocks.append(
                {
                    "object": "block",
                    "type": "code",
                    "code": {"rich_text": _text("\n".join(code)), "language": _code_lang(lang)},
                }
            )
        elif not stripped:
            flush_paragraph()
        elif m := re.match(r"^(#{1,6})\s+(.*)$", stripped):
            flush_paragraph()
            level = min(len(m.group(1)), 3)
            blocks.append(_block(f"heading_{level}", m.group(2).strip()))
        elif re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            flush_paragraph()
            blocks.append({"object": "block", "type": "divider", "divider": {}})
        elif m := re.match(r"^[-*+]\s+(.*)$", stripped):
            flush_paragraph()
            blocks.append(_block("bulleted_list_item", m.group(1)))
        elif m := re.match(r"^\d+[.)]\s+(.*)$", stripped):
            flush_paragraph()
            blocks.append(_block("numbered_list_item", m.group(1)))
        elif stripped.startswith(">"):
            flush_paragraph()
            blocks.append(_block("quote", stripped.lstrip(">").strip()))
        else:
            paragraph.append(stripped)
        i += 1
    flush_paragraph()
    return blocks


_CODE_LANGS = {"py": "python", "js": "javascript", "ts": "typescript", "sh": "shell", "bash": "shell"}


def _code_lang(lang: str) -> str:
    lang = lang.lower()
    return _CODE_LANGS.get(lang, lang if lang.isalpha() else "plain text")


# --- API --------------------------------------------------------------------


class NotionClient:
    def __init__(self, token: str):
        self.http = httpx.Client(
            base_url=API,
            timeout=30.0,
            headers={
                "Authorization": f"Bearer {token}",
                "Notion-Version": NOTION_VERSION,
                "Content-Type": "application/json",
            },
        )

    def _req(self, method: str, path: str, **kw) -> dict:
        resp = self.http.request(method, path, **kw)
        if resp.status_code >= 400:
            try:
                msg = resp.json().get("message", resp.text)
            except ValueError:
                msg = resp.text
            hint = ""
            if resp.status_code == 404:
                hint = " (페이지/데이터베이스를 통합(Integration)에 '연결'했는지 확인하세요)"
            raise NotionError(f"Notion API {resp.status_code}: {msg}{hint}")
        return resp.json()

    def create_post(self, title: str, markdown: str, tags: list[str], summary: str) -> dict:
        blocks = markdown_to_blocks(markdown)
        database_id = config.notion_database_id()
        if database_id:
            db = self._req("GET", f"/databases/{database_id}")
            parent = {"database_id": database_id}
            properties = self._db_properties(db.get("properties", {}), title, tags, summary)
        else:
            parent = {"page_id": config.notion_parent_page_id()}
            properties = {"title": {"title": _text(title)}}

        page = self._req(
            "POST",
            "/pages",
            json={
                "parent": parent,
                "icon": {"type": "emoji", "emoji": "📝"},
                "properties": properties,
                "children": blocks[:MAX_CHILDREN],
            },
        )
        for start in range(MAX_CHILDREN, len(blocks), MAX_CHILDREN):
            self._req(
                "PATCH",
                f"/blocks/{page['id']}/children",
                json={"children": blocks[start : start + MAX_CHILDREN]},
            )
        return {"id": page["id"], "url": page.get("url"), "blocks": len(blocks)}

    @staticmethod
    def _db_properties(schema: dict, title: str, tags: list[str], summary: str) -> dict:
        """데이터베이스에 있는 속성만 골라 채운다 (제목 + 선택적으로 태그/요약)."""
        props: dict = {}
        for name, spec in schema.items():
            kind = spec.get("type")
            low = name.lower()
            if kind == "title":
                props[name] = {"title": _text(title)}
            elif kind == "multi_select" and low in ("tags", "tag", "태그", "키워드"):
                props[name] = {"multi_select": [{"name": t.replace(",", " ")[:100]} for t in tags]}
            elif kind == "rich_text" and low in ("summary", "요약", "설명", "description"):
                props[name] = {"rich_text": _text(summary)}
            elif kind == "select" and low in ("status", "상태"):
                props[name] = {"select": {"name": "초안"}}
            elif kind == "status" and low in ("status", "상태"):
                pass  # status 옵션 이름은 DB마다 달라 건드리지 않는다
        return props
