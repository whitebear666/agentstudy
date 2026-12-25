import pytest

import database
from app.agent import replay


def test_replay_command_plays_only_safe_steps(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("replay@example.test", "hashed-password")
    run_id = database.add_agent_run(user["id"], "menu_generation_failed", [
        {"node": "validate_request", "status": "ok", "duration_ms": 2.5},
        {
            "node": "quality_check", "status": "error", "duration_ms": 4.1,
            "error_type": "ValueError", "error_message": "private details",
        },
    ])
    monkeypatch.setattr("sys.argv", ["replay", str(run_id)])

    replay.main()
    output = capsys.readouterr().out
    assert "安全轨迹播放（不会重新执行）" in output
    assert "validate_request · ok · 2.50 ms" in output
    assert "quality_check · error · 4.10 ms · ValueError" in output
    assert "private details" not in output


def test_replay_command_rejects_missing_run(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    monkeypatch.setattr("sys.argv", ["replay", "999"])
    with pytest.raises(SystemExit) as error:
        replay.main()
    assert error.value.code == 2
