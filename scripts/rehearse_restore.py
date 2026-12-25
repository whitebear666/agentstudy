"""在临时目录使用合成账号演练 SQLite 备份和应用层恢复。"""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import database
from scripts.backup_database import backup_database


def rehearse():
    # 仅供独立 CLI 进程使用，不连接配置中的真实数据库。
    original = database.DB_PATH
    started = perf_counter()
    try:
        with TemporaryDirectory(prefix="meal-restore-") as directory:
            root = Path(directory)
            database.DB_PATH = root / "live.db"
            database.initialize_database()
            user = database.create_user("restore-test@example.test", "synthetic-test-hash")
            database.save_profile(user["id"], {"cuisine": "清淡"})
            snapshot = backup_database(database.DB_PATH, root / "snapshot.db")
            restored = backup_database(snapshot, root / "restored.db")
            database.DB_PATH = restored
            found = database.find_user_by_email("restore-test@example.test")
            with database.connection_scope() as db:
                row = db.execute("SELECT profile_json FROM user_profiles WHERE user_id=?", (user["id"],)).fetchone()
                integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            if not found or found["id"] != user["id"] or not row or json.loads(row[0]).get("cuisine") != "清淡" or integrity != "ok":
                raise RuntimeError("恢复后的账号或资料校验失败")
            if os.name != "nt" and restored.stat().st_mode & 0o077:
                raise RuntimeError("恢复文件权限过宽")
    finally:
        database.DB_PATH = original
    return {"status": "passed", "integrity": "ok", "account_profile": "verified",
            "seconds": round(perf_counter() - started, 3), "scope": "临时合成数据，不代表目标服务器验收"}


if __name__ == "__main__":
    print(json.dumps(rehearse(), ensure_ascii=False, indent=2))
