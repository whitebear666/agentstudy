from datetime import date, timedelta

import database
import pytest
from app.agent.tools import AgentToolError, AgentToolRegistry, TOOL_DEFINITIONS
from models import Meal, RecipeMeta


def test_weather_uses_bounded_request_context_without_network():
    registry = AgentToolRegistry(user_id=None, recipes=[],
                                 weather_context={"weather": "rain", "temperature_c": 12})
    assert registry.call("get_weather", {}) == {
        "source": "request_context", "temperature_c": 12, "category": "rain",
    }
    registry.weather_context = {"weather": "rain", "temperature_c": float("nan")}
    assert registry.call("get_weather", {})["source"] == "mock"


@pytest.fixture
def tool_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "agent-tools.db")
    database.initialize_database()
    user = database.create_user("tools@example.test", "hashed-password")
    return user


def _recipes():
    return [
        Meal("家常豆腐", {"豆腐": "300g", "青椒": "1个"}, ["煎香"],
             meta=RecipeMeta(difficulty=2, cook_time_minutes=15),
             tags={"style": ["家常"], "meal_type": ["dinner"]}),
        Meal("红烧肉", {"猪肉": "300g"}, ["炖熟"],
             meta=RecipeMeta(difficulty=3, cook_time_minutes=60),
             tags={"style": ["浓郁"], "meal_type": ["dinner"]}),
    ]


def test_tool_registry_exposes_schemas_and_filters_recipes():
    registry = AgentToolRegistry(user_id=None, recipes=_recipes())
    assert set(TOOL_DEFINITIONS) == {
        "get_pantry", "get_expiring_items", "search_recipes", "get_nutrition",
        "get_recipe", "check_budget", "get_meal_history", "get_weather", "record_feedback",
    }
    results = registry.call("search_recipes", {
        "taste": "家常", "meal_type": "dinner", "ingredients": ["豆腐"], "max_minutes": 20,
    })
    assert [item["name"] for item in results] == ["家常豆腐"]
    assert registry.call("get_weather", {})["source"] == "mock"


def test_tool_registry_rejects_invalid_and_unknown_calls():
    registry = AgentToolRegistry(user_id=None, recipes=_recipes())
    with pytest.raises(AgentToolError, match="未授权"):
        registry.call("delete_user", {})
    with pytest.raises(AgentToolError, match="limit"):
        registry.call("search_recipes", {"limit": 0})
    with pytest.raises(AgentToolError, match="登录"):
        registry.call("get_pantry", {})


@pytest.mark.parametrize("name,arguments", [
    ("get_recipe", {}),
    ("get_pantry", {"user_id": 42}),
    ("search_recipes", {"limit": True}),
    ("get_expiring_items", {"days": 31}),
    ("get_nutrition", {"recipe_names": []}),
])
def test_registry_enforces_input_contract(name, arguments):
    registry = AgentToolRegistry(user_id=None, recipes=_recipes())
    with pytest.raises(AgentToolError, match="参数无效"):
        registry.call(name, arguments)


def test_registry_rejects_invalid_tool_output():
    registry = AgentToolRegistry(user_id=None, recipes=_recipes())
    registry._functions["get_weather"] = lambda: {"source": "mock"}
    with pytest.raises(AgentToolError, match="输出不符合契约"):
        registry.call("get_weather", {})


def test_pantry_history_and_feedback_tools_are_scoped_to_user(tool_db):
    other = database.create_user("other-tools@example.test", "hashed-password")
    database.upsert_pantry_item({"name": "豆腐", "quantity": 1, "unit": "盒", "category": "其他",
                                 "expiry_date": (date.today() + timedelta(days=1)).isoformat()}, tool_db["id"])
    database.upsert_pantry_item({"name": "鸡蛋", "quantity": 2, "unit": "个", "category": "其他"}, other["id"])
    database.add_menu_history(tool_db["id"], "旧菜单", {"menu": [{"meals": {"dinner": {
        "parts": {"main": {"name": "家常豆腐"}},
    }}}]})
    registry = AgentToolRegistry(user_id=tool_db["id"], recipes=_recipes())
    assert [item["name"] for item in registry.call("get_pantry", {})["items"]] == ["豆腐"]
    assert [item["name"] for item in registry.call("get_expiring_items", {"days": 2})["items"]] == ["豆腐"]
    assert registry.call("get_meal_history", {})["recipe_names"] == ["家常豆腐"]
    assert registry.call("record_feedback", {"dish_id": "家常豆腐", "verdict": "ate"}) == {"status": "recorded"}
    assert database.recently_eaten_recipes(tool_db["id"]) == ["家常豆腐"]


def test_nutrition_tool_reports_unknown_recipes_without_inventing_values():
    registry = AgentToolRegistry(user_id=None, recipes=_recipes())
    result = registry.call("get_nutrition", {"recipe_names": ["红烧肉", "不存在的菜"]})
    assert [item["name"] for item in result["items"]] == ["红烧肉"]
    assert result["unknown_recipes"] == ["不存在的菜"]
