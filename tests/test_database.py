from __future__ import annotations

import os
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import database
from scripts.check_deployment import resolve_database_argument


def test_relative_database_environment_path_is_project_root_relative(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MEAL_AGENT_DB", "instance/custom.db")
    assert database.resolve_database_path() == (database.ROOT / "instance" / "custom.db").resolve()
    absolute = tmp_path / "external.db"
    assert database.resolve_database_path(absolute) == absolute.resolve()
    assert resolve_database_argument(Path("instance/check.db")) == (database.ROOT / "instance" / "check.db").resolve()


def test_auth_session_survives_database_reinitialization(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("persist@example.test", "hashed-password")
    token = database.issue_session(user["id"])

    database.initialize_database()

    assert database.get_session_user(token) == {
        "id": user["id"],
        "email": "persist@example.test",
    }


def test_database_file_permissions_are_owner_only_on_posix(tmp_path, monkeypatch):
    if os.name == "nt":
        return
    path = tmp_path / "meal.db"
    monkeypatch.setattr(database, "DB_PATH", path)

    database.initialize_database()
    connection = database._connect()
    try:
        connection.execute("CREATE TABLE privacy_probe (value TEXT)")
        files = [path, Path(f"{path}-wal"), Path(f"{path}-shm")]
        assert all(not item.exists() or stat.S_IMODE(item.stat().st_mode) == 0o600 for item in files)
    finally:
        connection.close()

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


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


def test_feedback_summary_is_scoped_and_reports_recent_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    first = database.create_user("first@example.test", "hashed-password")
    second = database.create_user("second@example.test", "hashed-password")
    database.add_recipe_feedback(first["id"], "清炒西兰花", "like")
    database.add_recipe_feedback(first["id"], "红烧肉", "trouble")
    database.add_recipe_feedback(second["id"], "鱼香肉丝", "dislike")

    summary = database.recipe_feedback_summary(first["id"])
    assert summary["total"] == 2
    assert summary["by_type"] == {"like": 1, "trouble": 1}
    assert [row["recipe_name"] for row in summary["recent"]] == ["红烧肉", "清炒西兰花"]


def test_agent_runs_are_scoped_and_store_only_allowlisted_trace_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    first = database.create_user("trace-a@example.test", "hashed-password")
    second = database.create_user("trace-b@example.test", "hashed-password")
    database.add_agent_run(first["id"], "menu_generation", [{
        "node": "quality_check", "status": "error", "duration_ms": 12.4,
        "error_type": "ValueError", "prompt": "private text", "recipe": "secret dish",
    }])

    own = database.list_agent_runs(first["id"])
    assert len(own) == 1
    assert own[0]["trace"] == [{
        "node": "quality_check", "status": "error", "duration_ms": 12.4,
        "error_type": "ValueError",
    }]
    assert database.list_agent_runs(second["id"]) == []
    with database.connection_scope() as db:
        stored_steps = db.execute("SELECT node_name,status,error_type FROM agent_steps").fetchall()
    assert [(row["node_name"], row["status"], row["error_type"]) for row in stored_steps] == [
        ("quality_check", "error", "ValueError"),
    ]
    assert database.export_user_data(first["id"])["agent_runs"] == own


def test_agent_run_sanitizes_generic_tool_trace_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("trace-generic@example.test", "hashed-password")
    database.add_agent_run(user["id"], "agent_tool_loop", [{
        "node": "tool_call", "tool_name": "record_feedback", "status": "ok",
        "args_summary": {"field_count": 2, "dish_name_chars": 5, "dish_id": "secret-name"},
        "result_summary": {"status": "recorded", "user_id": user["id"]},
    }])
    step = database.list_agent_runs(user["id"])[0]["trace"][0]
    assert step["tool_name"] == "record_feedback"
    assert step["args_summary"] == {"field_count": 2, "dish_name_chars": 5}
    assert step["result_summary"] == {"status": "recorded"}
    assert "secret-name" not in str(step)


def test_agent_run_persists_only_safe_recipe_tool_summaries(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("trace-tools@example.test", "hashed-password")
    database.add_agent_run(user["id"], "recipe_tool_loop", [{
        "node": "recipe_tool", "tool_name": "search_recipes", "status": "ok", "duration_ms": 4,
        "args_summary": {"keyword_chars": 8, "limit": 3, "keyword": "private dish"},
        "result_summary": {"item_count": 2, "recipe_body": "private recipe"},
        "total_tokens": 42, "prompt": "private prompt",
    }])
    run = database.list_agent_runs(user["id"])[0]
    assert run["trace"][0]["tool_name"] == "search_recipes"
    assert run["trace"][0]["args_summary"] == {"keyword_chars": 8, "limit": 3}
    assert run["trace"][0]["result_summary"] == {"item_count": 2}
    assert run["trace"][0]["total_tokens"] == 42
    assert "private" not in str(run)


def test_agent_run_retention_is_capped_at_100(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("trace-limit@example.test", "hashed-password")
    for index in range(105):
        database.add_agent_run(user["id"], "menu_generation", [{"node": f"n{index}", "status": "ok"}])
    items = database.list_agent_runs(user["id"], 100)
    assert len(items) == 100
    assert items[0]["trace"][0]["node"] == "n104"


def test_agent_session_is_account_scoped_and_excludes_raw_history(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    first = database.create_user("session-a@example.test", "hashed-password")
    second = database.create_user("session-b@example.test", "hashed-password")
    database.save_agent_session(first["id"], {"people": 4, "avoid": ["香菜"], "private_text": "不要保存"}, ["people", "private_text"])
    assert database.load_agent_session(first["id"]) == {
        "prefs": {"people": 4, "avoid": ["香菜"]}, "confirmed_fields": ["people"],
    }
    assert database.load_agent_session(second["id"]) == {}
    assert database.export_user_data(first["id"])["agent_session"] == database.load_agent_session(first["id"])
    database.delete_user(first["id"])
    assert database.load_agent_session(first["id"]) == {}


def test_account_export_includes_mcp_audit_without_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("audit-export@example.test", "hashed-password")
    database.add_mcp_audit_event(user["id"], "record_feedback", "write_low", "success")
    exported = database.export_user_data(user["id"])
    assert exported["mcp_audit"][0]["tool_name"] == "record_feedback"
    assert "token" not in str(exported["mcp_audit"][0]).casefold()


def test_recently_eaten_recipes_are_seven_day_account_scoped_and_deduplicated(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    first = database.create_user("eaten-a@example.test", "hashed-password")
    second = database.create_user("eaten-b@example.test", "hashed-password")
    database.add_recipe_feedback(first["id"], "清蒸鱼", "ate")
    database.add_recipe_feedback(first["id"], "清蒸鱼", "ate")
    database.add_recipe_feedback(first["id"], "红烧肉", "skipped")
    database.add_recipe_feedback(second["id"], "番茄炒蛋", "ate")
    old = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    with database.connection_scope() as db:
        db.execute(
            "UPDATE recipe_feedback SET created_at=? WHERE user_id=? AND recipe_name=?",
            (old, first["id"], "清蒸鱼"),
        )

    assert database.recently_eaten_recipes(first["id"]) == []
    assert database.recently_eaten_recipes(second["id"]) == ["番茄炒蛋"]
    database.add_recipe_feedback(first["id"], "清蒸鱼", "ate")
    database.add_recipe_feedback(first["id"], "清蒸鱼", "ate")
    assert database.recently_eaten_recipes(first["id"]) == ["清蒸鱼"]


def test_menu_adoption_stats_matches_feedback_to_recommendations_and_aggregates_privately(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    first = database.create_user("stats-a@example.test", "hashed-password")
    second = database.create_user("stats-b@example.test", "hashed-password")
    first_menu = {"menu": [{"meals": {
        "lunch": {"parts": {"main": {"name": "清蒸鱼"}, "side": {"name": "青菜"}}},
        "dinner": {"parts": {"main": {"name": "清蒸鱼"}}},
    }}]}
    database.add_menu_history(first["id"], "菜单A", first_menu)
    database.add_menu_history(second["id"], "菜单B", {"menu": [{"meals": {
        "dinner": {"parts": {"main": {"name": "番茄炒蛋"}}},
    }}]})
    database.add_recipe_feedback(first["id"], "清蒸鱼", "ate")
    database.add_recipe_feedback(first["id"], "青菜", "skipped")
    database.add_recipe_feedback(first["id"], "没有被推荐的菜", "ate")
    database.add_recipe_feedback(second["id"], "番茄炒蛋", "ate")

    assert database.menu_adoption_stats(first["id"]) == {
        "window_days": 30, "recommendations": 3, "adopted": 1,
        "skipped": 1, "adoption_rate_percent": 33.3,
    }
    assert database.menu_adoption_stats() == {
        "window_days": 30, "recommendations": 4, "adopted": 2,
        "skipped": 1, "adoption_rate_percent": 50.0,
    }


def test_position_feedback_is_scoped_and_idempotent(tmp_path, monkeypatch):
    import pytest

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    owner = database.create_user("owner@example.test", "hash")["id"]
    other = database.create_user("other@example.test", "hash")["id"]
    menu = {"menu": [{"day": 1, "meals": {
        "lunch": {"parts": {"main": {"name": "清蒸鱼"}}},
        "dinner": {"parts": {"main": {"name": "清蒸鱼"}}},
    }}]}
    history = database.add_menu_history(owner, "菜单", menu)
    assert database.add_position_feedback(owner, "清蒸鱼", "ate", history, 1, "dinner", "main")
    assert not database.add_position_feedback(owner, "清蒸鱼", "ate", history, 1, "dinner", "main")
    with pytest.raises(ValueError):
        database.add_position_feedback(other, "清蒸鱼", "ate", history, 1, "lunch", "main")
    with pytest.raises(ValueError):
        database.add_position_feedback(owner, "错菜", "ate", history, 1, "lunch", "main")
    stats = database.menu_adoption_stats(owner)
    assert stats["recommendations"] == 2 and stats["adopted"] == 1


def test_stats_command_prints_adoption_rate_without_personal_details(tmp_path, monkeypatch, capsys):
    import scripts.stats as stats_script

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("private-stats@example.test", "hashed-password")
    database.add_menu_history(user["id"], "个人菜谱标题", {"menu": []})
    monkeypatch.setattr("sys.argv", ["stats.py"])

    stats_script.main()
    output = capsys.readouterr().out
    assert "推荐采纳率：暂无数据" in output
    assert "private-stats@example.test" not in output
    assert "个人菜谱标题" not in output
