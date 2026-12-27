import asyncio
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import mcp_server
import database
from mcp.shared.memory import create_connected_server_and_client_session


def test_readonly_plan_does_not_write_price_cache(tmp_path, monkeypatch):
    from skills.price_fetcher import PriceFetcher

    cache = tmp_path / "prices.json"
    cache.write_text('{}', encoding="utf-8")
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(cache))
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("readonly@example.test", "hash")
    monkeypatch.setenv("MEAL_AGENT_MCP_SESSION_TOKEN", database.issue_session(user["id"]))
    monkeypatch.setenv("MEAL_AGENT_LLM_MENU_PROPOSAL", "0")
    result = mcp_server.plan_menu(days=1, budget=1000)
    assert "days" in result
    from app.agent.tools import AgentToolRegistry

    AgentToolRegistry(user_id=user["id"]).call("check_budget", {"shopping_list": {"鸡蛋": "2个"}, "budget": 20})
    assert cache.read_text(encoding="utf-8") == '{}'


def test_search_and_recipe_detail_are_read_only_recipe_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    data = [{
        "name": "西红柿炒蛋",
        "ingredients": {"西红柿": "2个", "鸡蛋": "3个"},
        "steps": ["切块", "炒熟"],
        "tags": {"method": ["炒"]},
        "meta": {"difficulty": 1, "cook_time_minutes": 15},
    }]
    monkeypatch.setattr(mcp_server, "_recipes", lambda: data)
    assert mcp_server.search_recipes("鸡蛋")[0]["name"] == "西红柿炒蛋"
    assert mcp_server.search_recipes("" ) == []
    assert mcp_server.get_recipe("西红柿炒蛋")["steps"] == ["切块", "炒熟"]
    assert "error" in mcp_server.get_recipe("不存在")
    with database.connection_scope() as db:
        events = db.execute("SELECT tool_name,permission,outcome FROM mcp_audit_events ORDER BY id").fetchall()
    assert [(row["tool_name"], row["permission"], row["outcome"]) for row in events] == [
        ("search_recipes", "read", "success"),
        ("search_recipes", "read", "invalid_input"),
        ("get_recipe", "read", "success"),
        ("get_recipe", "read", "not_found"),
    ]


MCP_TOOLS = {"search_recipes", "get_recipe", "plan_menu", "record_feedback", "update_pantry_item",
             "get_pantry", "get_expiring_items", "get_nutrition", "check_budget", "get_meal_history", "get_weather"}


def test_mcp_server_registers_permission_scoped_tools():
    tools = asyncio.run(mcp_server.mcp.list_tools())
    by_name = {tool.name: tool for tool in tools}
    assert set(by_name) == MCP_TOOLS
    assert by_name["plan_menu"].meta["permission"] == "read"
    assert by_name["record_feedback"].meta["permission"] == "write_low"
    assert by_name["update_pantry_item"].meta["permission"] == "write_confirm"


def test_mcp_protocol_initializes_and_exposes_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "mcp.db")
    monkeypatch.delenv("MEAL_AGENT_MCP_SESSION_TOKEN", raising=False)

    async def check():
        async with create_connected_server_and_client_session(mcp_server.mcp) as session:
            await session.initialize()
            result = await session.list_tools()
            assert {tool.name for tool in result.tools} == MCP_TOOLS
            pantry = await session.call_tool("get_pantry", {})
            assert "需要有效的应用登录会话" in str(pantry.content)
            reply = await session.call_tool("get_recipe", {"name": "not present"})
            assert reply.isError is False
            denied = await session.call_tool("update_pantry_item", {
                "name": "鸡蛋", "quantity": 6, "unit": "个",
            })
            assert denied.isError is False
            assert "需要有效的应用登录会话" in str(denied.content)
            assert database.list_pantry() == []
    asyncio.run(check())


def test_mcp_pantry_read_is_scoped_to_authenticated_user(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    first = database.create_user("first@example.test", "hash")
    second = database.create_user("second@example.test", "hash")
    database.upsert_pantry_item({"name": "鸡蛋", "quantity": 3, "unit": "个", "category": "其他"}, first["id"])
    database.upsert_pantry_item({"name": "牛奶", "quantity": 2, "unit": "盒", "category": "其他"}, second["id"])
    monkeypatch.setenv("MEAL_AGENT_MCP_SESSION_TOKEN", database.issue_session(first["id"]))
    assert [item["name"] for item in mcp_server.get_pantry()["items"]] == ["鸡蛋"]
    monkeypatch.delenv("MEAL_AGENT_MCP_SESSION_TOKEN")
    assert "error" in mcp_server.get_pantry()


def test_confirm_protected_pantry_write_has_no_side_effect_without_valid_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("mcp@example.test", "hashed-password")
    session = database.issue_session(user["id"])
    monkeypatch.setenv("MEAL_AGENT_MCP_SESSION_TOKEN", session)
    monkeypatch.setenv("MEAL_AGENT_MCP_CONFIRM_TOKEN", "operator-confirmation")

    pending = mcp_server.update_pantry_item("鸡蛋", 6, "个")
    invalid = mcp_server.update_pantry_item("鸡蛋", 6, "个", "wrong-token")
    assert pending["status"] == "pending_confirmation"
    assert invalid["status"] == "denied"
    assert database.list_pantry(user["id"]) == []
    assert [event["outcome"] for event in database.list_mcp_audit_events(user["id"])] == [
        "invalid_confirmation", "pending_confirmation",
    ]

    updated = mcp_server.update_pantry_item("鸡蛋", 6, "个", "operator-confirmation")
    assert updated == {"status": "updated"}
    assert database.list_pantry(user["id"])[0]["quantity"] == 6
    assert "operator-confirmation" not in str(database.list_mcp_audit_events(user["id"]))
    assert session not in str(database.list_mcp_audit_events(user["id"]))


def test_low_risk_feedback_requires_login_and_is_audited(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("feedback@example.test", "hashed-password")
    session = database.issue_session(user["id"])
    monkeypatch.setenv("MEAL_AGENT_MCP_SESSION_TOKEN", session)

    monkeypatch.setenv("MEAL_AGENT_MCP_SESSION_TOKEN", "invalid-session")
    denied = mcp_server.record_feedback("清蒸鱼", "like")
    monkeypatch.setenv("MEAL_AGENT_MCP_SESSION_TOKEN", session)
    recorded = mcp_server.record_feedback("清蒸鱼", "like")
    assert denied["status"] == "denied"
    assert recorded["status"] == "recorded"
    assert database.recipe_feedback_preferences(user["id"])["favorites"] == ["清蒸鱼"]
    assert [event["outcome"] for event in database.list_mcp_audit_events(user["id"])] == ["success"]


def test_plan_menu_uses_authenticated_pantry_without_persisting_artifacts(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "meal.db")
    database.initialize_database()
    user = database.create_user("planner@example.test", "hashed-password")
    session = database.issue_session(user["id"])
    monkeypatch.setenv("MEAL_AGENT_MCP_SESSION_TOKEN", session)
    database.upsert_pantry_item({"name": "鸡蛋", "quantity": 4, "unit": "个", "category": "蛋类"}, user["id"])
    other = database.create_user("planner-other@example.test", "hashed-password")
    other_session = database.issue_session(other["id"])
    database.upsert_pantry_item({"name": "豆腐", "quantity": 1, "unit": "盒", "category": "豆制品"}, other["id"])
    calls = {}

    class FakeAgent:
        def run(self, prefs, save_output, pantry_data, shopping_optimizer):
            calls.update({"days": prefs.days, "save_output": save_output, "pantry": pantry_data})
            meal_set = SimpleNamespace(main=SimpleNamespace(name="番茄炒蛋"), side=None, staple=None, soup=None, extras=[])
            plan = SimpleNamespace(day_index=1, breakfast=meal_set, lunch=meal_set, dinner=meal_set)
            return [plan], {"鸡蛋": "2个"}

    monkeypatch.setattr(mcp_server, "GroceryMealAgent", FakeAgent)
    response = mcp_server.plan_menu(people=2, days=1)
    assert response["days"][0]["dinner"]["main"] == "番茄炒蛋"
    assert response["shopping_list"] == {"鸡蛋": "2个"}
    assert calls["days"] == 1 and calls["save_output"] is False
    assert "鸡蛋" in calls["pantry"]
    assert "豆腐" not in calls["pantry"]
    assert database.list_menu_history(user["id"]) == []

    monkeypatch.setenv("MEAL_AGENT_MCP_SESSION_TOKEN", other_session)
    mcp_server.plan_menu(people=2, days=1)
    assert "豆腐" in calls["pantry"] and "鸡蛋" not in calls["pantry"]


def test_real_stdio_client_smoke_and_authenticated_menu_plan(tmp_path, monkeypatch):
    db_path = tmp_path / "stdio.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    database.initialize_database()
    user = database.create_user("stdio@example.test", "hashed-password")
    session = database.issue_session(user["id"])
    env = os.environ.copy()
    env.update({
        "PYTHON": sys.executable,
        "MEAL_AGENT_DB": str(db_path),
        "MEAL_AGENT_MCP_SESSION_TOKEN": session,
    })
    completed = subprocess.run(
        [sys.executable, str(mcp_server.ROOT / "scripts" / "check_mcp_stdio.py")],
        cwd=mcp_server.ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=90,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    for mode in ("script", "module"):
        assert result[mode] == {
            "protocol": "stdio", "discovered_tools": len(MCP_TOOLS), "recipe_query": "ok",
            "permissions": "ok", "unconfirmed_write": "pending_confirmation", "personal_plan": "ok",
        }
    assert database.list_pantry(user["id"]) == []
    assert database.list_menu_history(user["id"]) == []
