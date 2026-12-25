"""使用临时合成数据库验证旧版轨迹表迁移和备份回滚。"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import database
from scripts.backup_database import backup_database


def rehearse():
    original = database.DB_PATH
    started = perf_counter()
    try:
        with TemporaryDirectory(prefix="meal-upgrade-") as directory:
            root = Path(directory)
            database.DB_PATH = root / "live.db"
            with closing(sqlite3.connect(database.DB_PATH)) as db:
                db.executescript("""
                    CREATE TABLE agent_runs (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
                        run_type TEXT NOT NULL, trace_json TEXT NOT NULL, created_at TEXT NOT NULL);
                    CREATE TABLE agent_steps (id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL,
                        step_index INTEGER NOT NULL, node_name TEXT NOT NULL, status TEXT NOT NULL,
                        duration_ms REAL NOT NULL DEFAULT 0, error_type TEXT, UNIQUE(run_id, step_index));
                    INSERT INTO agent_runs VALUES (1, 1, 'menu', '[]', 'synthetic');
                    INSERT INTO agent_steps VALUES (1, 1, 0, 'validate', 'ok', 1, NULL);
                """)
            snapshot = backup_database(database.DB_PATH, root / "before.db")
            database.initialize_database()
            database.initialize_database()
            with database.connection_scope() as db:
                columns = {row[1] for row in db.execute("PRAGMA table_info(agent_steps)")}
                step = db.execute("SELECT node_name, tool_name FROM agent_steps WHERE id=1").fetchone()
                integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            if not {"tool_name", "args_summary_json", "result_summary_json", "total_tokens"} <= columns or not step or step[0] != "validate" or step[1] is not None or integrity != "ok":
                raise RuntimeError("升级后数据或迁移校验失败")
            restored = backup_database(snapshot, root / "rollback.db")
            with closing(sqlite3.connect(restored)) as db:
                columns = {row[1] for row in db.execute("PRAGMA table_info(agent_steps)")}
                step = db.execute("SELECT node_name FROM agent_steps WHERE id=1").fetchone()
                integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            if "tool_name" in columns or not step or step[0] != "validate" or integrity != "ok":
                raise RuntimeError("回滚后数据或版本校验失败")
    finally:
        database.DB_PATH = original
    return {"status": "passed", "migration": "verified", "rollback": "verified",
            "seconds": round(perf_counter() - started, 3), "scope": "temporary_synthetic_database"}


if __name__ == "__main__":
    print(json.dumps(rehearse(), ensure_ascii=False, indent=2))
