from __future__ import annotations

from datetime import datetime, timedelta, timezone

import database


def test_login_throttle_cleanup_removes_expired_rows_but_keeps_active_locks(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    active_until = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    with database.connection_scope() as db:
        db.executemany(
            "INSERT INTO login_throttles(identifier_hash,failures,window_started_at,locked_until) VALUES(?,?,?,?)",
            [
                ("expired", 1, old, None),
                ("active-lock", 5, old, active_until),
            ],
        )

    database.record_login_failure("fresh")

    with database.connection_scope() as db:
        remaining = {row["identifier_hash"] for row in db.execute(
            "SELECT identifier_hash FROM login_throttles"
        )}
    assert remaining == {"active-lock", "fresh"}
