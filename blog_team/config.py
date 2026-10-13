"""환경 설정. `.env` 파일이 있으면 먼저 읽어 환경 변수로 올린다."""

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "jobs"
OUTPUT_DIR = ROOT / "output"


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if value and key not in os.environ:
            os.environ[key] = value


_load_dotenv(ROOT / ".env")


def model() -> str:
    return os.getenv("BLOG_TEAM_MODEL", "claude-opus-5-5")


def anthropic_configured() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def _notion_id(raw: str | None) -> str | None:
    """Notion URL 또는 ID에서 32자리 ID를 뽑아낸다."""
    if not raw:
        return None
    found = re.findall(
        r"(?<![0-9a-fA-F])([0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12})(?![0-9a-fA-F])",
        raw.split("?")[0],  # ?v= 뒤는 데이터베이스 '보기' ID라 제외
    )
    return found[-1].replace("-", "") if found else None


def notion_token() -> str | None:
    return os.getenv("NOTION_TOKEN") or None


def notion_database_id() -> str | None:
    return _notion_id(os.getenv("NOTION_DATABASE_ID"))


def notion_parent_page_id() -> str | None:
    return _notion_id(os.getenv("NOTION_PARENT_PAGE_ID"))


def notion_configured() -> bool:
    return bool(notion_token() and (notion_database_id() or notion_parent_page_id()))


def status() -> dict:
    return {
        "model": model(),
        "anthropic": anthropic_configured(),
        "notion": notion_configured(),
        "notion_target": (
            "database" if notion_database_id() else "page" if notion_parent_page_id() else None
        ),
    }
