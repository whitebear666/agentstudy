import pytest

import database
from app.agent import replay
from app.agent.tools import AgentToolRegistry
from models import Meal


def test_explicit_read_only_verification_checks_summaries():
    registry = AgentToolRegistry(None, recipes=[Meal("蒸蛋", {"鸡蛋": "2个"}, ["蒸熟"])])
    trace = [{"node": "tool_call", "tool_name": "get_recipe", "status": "ok",
              "result_summary": {"found": True, "ingredient_count": 1, "step_count": 1}}]
    inputs = [{"name": "get_recipe", "arguments": {"name": "蒸蛋"}}]
    assert replay.verify_tool_summaries(trace, inputs, registry) == [{"tool": "get_recipe", "status": "match"}]
    trace[0]["result_summary"]["step_count"] = 2
    assert replay.verify_tool_summaries(trace, inputs, registry)[0]["status"] == "mismatch"
    del trace[0]["result_summary"]
    assert replay.verify_tool_summaries(trace, inputs, registry)[0]["status"] == "unverified"


@pytest.mark.parametrize("name", ["get_pantry", "get_meal_history", "record_feedback"])
def test_verification_rejects_private_or_write_tools_before_execution(name):
    class Registry:
        def call(self, *args):
            pytest.fail("不应执行")

    trace = [{"node": "tool_call", "tool_name": name, "status": "ok"}]
    with pytest.raises(ValueError):
        replay.verify_tool_summaries(trace, [{"name": name, "arguments": {}}], Registry())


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
