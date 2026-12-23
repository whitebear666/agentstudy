"""使用 SQLite 在线备份 API 创建并校验数据库副本。"""

from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path

import database
from tools import resolve_project_path


def backup_database(source: Path, destination: Path) -> Path:
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    if source == destination:
        raise ValueError("备份目标不能与源数据库相同")
    if not source.is_file():
        raise FileNotFoundError(f"源数据库不存在：{source}")
    if destination.exists():
        raise FileExistsError(f"备份目标已存在：{destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".partial")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    descriptor = os.open(partial, flags, 0o600)
    os.close(descriptor)

    source_uri = source.as_uri() + "?mode=ro"
    try:
        src = sqlite3.connect(source_uri, uri=True, timeout=10)
        try:
            dst = sqlite3.connect(partial, timeout=10)
            try:
                src.backup(dst)
                result = dst.execute("PRAGMA integrity_check").fetchone()[0]
                if result != "ok":
                    raise sqlite3.DatabaseError(f"备份完整性检查失败：{result}")
            finally:
                dst.close()
        finally:
            src.close()
        os.link(partial, destination)
        partial.unlink()
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description="在线备份并校验 SQLite 数据库")
    parser.add_argument("destination", type=Path, help="备份文件目标路径")
    parser.add_argument("--db", type=Path, help="源数据库；默认使用 MEAL_AGENT_DB 配置")
    args = parser.parse_args()
    source = database.resolve_database_path(args.db) if args.db else database.DB_PATH
    target = resolve_project_path(args.destination)
    print(f"备份完成并通过完整性检查：{backup_database(source, target)}")


if __name__ == "__main__":
    main()
