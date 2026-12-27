"""Cross-platform, read-only deployment smoke check for the running app."""

from __future__ import annotations

import argparse
import os
import stat
import sqlite3
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from urllib.parse import quote, urlsplit


ROOT = Path(__file__).resolve().parents[1]


def _is_https_origin(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and parsed.path in ("", "/")
            and not parsed.query
            and not parsed.fragment
            and "*" not in parsed.netloc
            and (parsed.port is None or 1 <= parsed.port <= 65535)
        )
    except ValueError:
        return False


def check(production: bool, api_base: str, db_path: Path) -> None:
    required = [ROOT / "frontend" / "dist" / "index.html", db_path]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError("缺少部署文件：" + ", ".join(missing))
    print("通过：前端构建产物和 SQLite 文件存在")

    if production:
        origins = [item.strip() for item in os.getenv("MEAL_AGENT_ALLOWED_ORIGINS", "").split(",") if item.strip()]
        if os.getenv("COOKIE_SECURE") != "1":
            raise RuntimeError("生产环境必须设置 COOKIE_SECURE=1")
        if not origins or any(not _is_https_origin(item) for item in origins):
            raise RuntimeError("生产来源白名单必须是 HTTPS 地址")
        if os.name != "nt":
            for path in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
                if path.exists() and stat.S_IMODE(path.stat().st_mode) & 0o077:
                    raise RuntimeError("生产 SQLite 数据库及 WAL/SHM 文件权限必须限制为仅所有者可访问（建议 0600）")
        print("通过：生产 Cookie 与 HTTPS 来源配置")

    db_uri_path = quote(db_path.resolve().as_posix(), safe="/:")
    connection = sqlite3.connect(f"file:{db_uri_path}?mode=ro", uri=True, timeout=5)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        connection.close()
    if result != "ok":
        raise RuntimeError(f"SQLite 完整性检查失败：{result}")
    print("通过：SQLite 完整性检查")

    try:
        with urlopen(f"{api_base.rstrip('/')}/api/health", timeout=5) as response:
            if response.status != 200:
                raise RuntimeError(f"API 健康检查返回 {response.status}")
        request = Request(f"{api_base.rstrip('/')}/api/state")
        try:
            with urlopen(request, timeout=5) as response:
                status = response.status
        except HTTPError as error:
            status = error.code
    except URLError as error:
        raise RuntimeError(f"无法连接 API：{error}") from error
    if status != 401:
        raise RuntimeError(f"匿名 API 请求应返回 401，实际为 {status}")
    print("通过：API 健康状态与未登录访问拦截")


def resolve_database_argument(path: Path) -> Path:
    candidate = path.expanduser()
    return (candidate if candidate.is_absolute() else ROOT / candidate).resolve()


def check_public_origin(origin: str) -> None:
    """通过系统 TLS 校验访问公开入口，不发送账号凭据。"""
    if not _is_https_origin(origin):
        raise RuntimeError("公网入口必须是有效的 HTTPS 源地址")
    base = origin.rstrip("/")
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            raise RuntimeError("公网入口不应重定向")

    open_public = build_opener(NoRedirect).open

    try:
        with open_public(base + "/", timeout=10) as response:
            if response.status != 200 or "text/html" not in response.headers.get("Content-Type", ""):
                raise RuntimeError("公网首页未返回 HTML 页面")
        with open_public(base + "/api/health", timeout=10) as response:
            if response.status != 200 or "application/json" not in response.headers.get("Content-Type", ""):
                raise RuntimeError("公网健康接口未返回 JSON")
        try:
            with open_public(base + "/api/state", timeout=10) as response:
                status = response.status
        except HTTPError as error:
            status = error.code
        if status != 401:
            raise RuntimeError(f"公网匿名请求应返回 401，实际为 {status}")
    except (URLError, HTTPError) as error:
        raise RuntimeError("公网入口连接或 TLS 验证失败") from error
    print("通过：公网 HTTPS 首页、健康接口及匿名拦截")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default=os.getenv("API_BASE", "http://127.0.0.1:8000"))
    parser.add_argument("--db", type=Path, default=Path(os.getenv("MEAL_AGENT_DB", ROOT / "instance" / "meal_agent.db")))
    parser.add_argument("--production", action="store_true", help="同时验证 HTTPS Cookie 和来源白名单")
    parser.add_argument("--public-origin", help="可选：检查 HTTPS 公网入口，例如 https://meals.example.com")
    args = parser.parse_args()
    db_path = resolve_database_argument(args.db)
    try:
        check(args.production, args.api_base, db_path)
        if args.public_origin:
            check_public_origin(args.public_origin)
    except (OSError, sqlite3.Error, RuntimeError) as error:
        print(f"部署检查失败：{error}", file=sys.stderr)
        return 1
    print("部署冒烟检查通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
