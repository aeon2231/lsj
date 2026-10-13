"""블로그 제작팀 대시보드 실행:  python run.py  →  http://localhost:8000"""

import argparse
import os
import threading
import webbrowser

import uvicorn

from blog_team import config  # noqa: F401  (.env 로드)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="블로그 제작팀 대시보드")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--no-browser", action="store_true", help="브라우저 자동 열기 끄기")
    args = parser.parse_args()

    url = f"http://{'localhost' if args.host in ('0.0.0.0', '127.0.0.1') else args.host}:{args.port}"
    print(f"\n  📝 블로그 제작팀 대시보드: {url}\n")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run("blog_team.server:app", host=args.host, port=args.port, log_level="warning")
