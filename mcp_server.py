"""家庭菜单 MCP 服务端。

作用：通过官方 MCP SDK 提供公开查询和按账号授权的工具。
关联模块：复用 Agent 工具注册表与 SQLite；个人数据需要有效登录会话，库存写入还需确认令牌。
启动：python mcp_server.py（使用 MCP 标准输入/输出传输）。
"""

from __future__ import annotations

import json
import hmac
import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

from mcp.server.fastmcp import FastMCP
import database
from agent import GroceryMealAgent
from models import UserPrefs
from app.agent.tools import AgentToolRegistry

ROOT = Path(__file__).resolve().parent
mcp = FastMCP("今天吃点啥菜谱")


def _read_tool(name: str, arguments: dict, personal: bool = False):
    user = _authenticate() if personal else None
    if personal and user is None:
        database.add_mcp_audit_event(None, name, "read", "unauthorized")
        return {"error": "需要有效的应用登录会话"}
    user_id = user["id"] if user else None
    try:
        result = AgentToolRegistry(user_id=user_id).call(name, arguments)
    except Exception:
        database.add_mcp_audit_event(user_id, name, "read", "error")
        return {"error": "只读工具执行失败，请检查参数"}
    database.add_mcp_audit_event(user_id, name, "read", "success")
    return result


@mcp.tool(meta={"permission": "read"})
def get_pantry() -> Dict[str, Any]:
    """查询当前登录账号的库存。"""
    return _read_tool("get_pantry", {}, personal=True)


@mcp.tool(meta={"permission": "read"})
def get_expiring_items(days: int = 3) -> Dict[str, Any]:
    """查询当前账号未来指定天数内临期的库存。"""
    return _read_tool("get_expiring_items", {"days": days}, personal=True)


@mcp.tool(meta={"permission": "read"})
def get_nutrition(recipe_names: List[str]) -> Dict[str, Any]:
    """按公开菜名估算营养；无法计算的食材不视为零。"""
    return _read_tool("get_nutrition", {"recipe_names": recipe_names})


@mcp.tool(meta={"permission": "read"})
def check_budget(shopping_list: Dict[str, str], budget: float) -> Dict[str, Any]:
    """按参考价检查预算；数据不足时无法确定是否在预算内。"""
    return _read_tool("check_budget", {"shopping_list": shopping_list, "budget": budget})


@mcp.tool(meta={"permission": "read"})
def get_meal_history(days: int = 30) -> Dict[str, Any]:
    """查询当前账号近期菜单菜名。"""
    return _read_tool("get_meal_history", {"days": days}, personal=True)


@mcp.tool(meta={"permission": "read"})
def get_weather() -> Dict[str, Any]:
    """读取模拟天气上下文，不代表实时天气。"""
    return _read_tool("get_weather", {})


@lru_cache(maxsize=1)
def _recipes() -> List[Dict[str, Any]]:
    path = ROOT / "data" / "recipes_tagged.json"
    if not path.exists():
        path = ROOT / "data" / "recipes.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return [item for item in data if isinstance(item, dict) and isinstance(item.get("name"), str)]


@mcp.tool(meta={"permission": "read"})
def search_recipes(keyword: str, limit: int = 10) -> List[Dict[str, Any]]:
    """按菜名或食材关键词搜索公开菜谱。最多返回 20 条。"""
    query = keyword.strip().casefold()
    if not query or len(query) > 80:
        database.add_mcp_audit_event(None, "search_recipes", "read", "invalid_input")
        return []
    bounded_limit = min(max(int(limit), 1), 20)
    results = []
    for recipe in _recipes():
        ingredients = recipe.get("ingredients", {})
        haystack = " ".join([recipe["name"], *map(str, ingredients.keys())]).casefold()
        if query in haystack:
            results.append({
                "name": recipe["name"],
                "ingredients": ingredients,
                "difficulty": recipe.get("meta", {}).get("difficulty") if isinstance(recipe.get("meta"), dict) else None,
                "cook_time_minutes": recipe.get("meta", {}).get("cook_time_minutes") if isinstance(recipe.get("meta"), dict) else None,
            })
            if len(results) >= bounded_limit:
                break
    database.add_mcp_audit_event(None, "search_recipes", "read", "success")
    return results


@mcp.tool(meta={"permission": "read"})
def get_recipe(name: str) -> Dict[str, Any]:
    """按菜名精确读取一道公开菜谱的食材、步骤和标签。"""
    query = name.strip().casefold()
    if not query or len(query) > 120:
        database.add_mcp_audit_event(None, "get_recipe", "read", "invalid_input")
        return {"error": "菜名无效"}
    for recipe in _recipes():
        if recipe["name"].strip().casefold() == query:
            database.add_mcp_audit_event(None, "get_recipe", "read", "success")
            return {
                "name": recipe["name"],
                "ingredients": recipe.get("ingredients", {}),
                "steps": recipe.get("steps", []),
                "tags": recipe.get("tags", {}),
                "meta": recipe.get("meta", {}),
            }
    database.add_mcp_audit_event(None, "get_recipe", "read", "not_found")
    return {"error": "未找到该菜谱"}


def _meal_set_payload(meal_set) -> Dict[str, Any]:
    payload = {}
    for role in ("main", "side", "staple", "soup"):
        meal = getattr(meal_set, role, None)
        if meal is not None:
            payload[role] = meal.name
    extras = [meal.name for meal in getattr(meal_set, "extras", [])]
    if extras:
        payload["extras"] = extras
    return payload


@mcp.tool(meta={"permission": "read"})
def plan_menu(people: int = 2, days: int = 7, budget: float | None = None, avoid: List[str] | None = None) -> Dict[str, Any]:
    """[read] 为当前登录账号规划菜单和购物清单，不写入菜单历史或文件。"""
    user = _authenticate()
    if user is None:
        database.add_mcp_audit_event(None, "plan_menu", "read", "unauthorized")
        return {"error": "规划个人菜单需要有效的应用登录会话"}
    if type(people) is not int or not 1 <= people <= 10 or type(days) is not int or not 1 <= days <= 7:
        database.add_mcp_audit_event(user["id"], "plan_menu", "read", "invalid_input")
        return {"error": "人数须为1到10人，天数须为1到7天"}
    if budget is not None and (type(budget) not in {int, float} or not math.isfinite(budget) or budget < 0):
        database.add_mcp_audit_event(user["id"], "plan_menu", "read", "invalid_input")
        return {"error": "预算必须为非负数字"}
    if avoid is not None and (not isinstance(avoid, list) or len(avoid) > 40 or any(not isinstance(item, str) or len(item) > 40 for item in avoid)):
        database.add_mcp_audit_event(user["id"], "plan_menu", "read", "invalid_input")
        return {"error": "忌口列表无效"}
    prefs = UserPrefs(people=people, days=days, budget=budget, avoid=avoid or None)
    pantry = {item["name"]: item for item in database.list_pantry(user["id"])}
    try:
        from skills.price_fetcher import PriceFetcher
        from skills.shopping_list_optimizer import ShoppingListOptimizer

        optimizer = ShoppingListOptimizer(PriceFetcher(persist_cache=False))
        plans, shopping = GroceryMealAgent().run(prefs, save_output=False, pantry_data=pantry,
                                                shopping_optimizer=optimizer)
    except Exception as exc:
        database.add_mcp_audit_event(user["id"], "plan_menu", "read", "error")
        return {"error": f"菜单规划失败（{type(exc).__name__}），请稍后重试"}
    database.add_mcp_audit_event(user["id"], "plan_menu", "read", "success")
    return {
        "days": [{
            "day": plan.day_index,
            "breakfast": _meal_set_payload(plan.breakfast),
            "lunch": _meal_set_payload(plan.lunch),
            "dinner": _meal_set_payload(plan.dinner),
        } for plan in plans],
        "shopping_list": shopping,
    }


def _authenticate():
    database.initialize_database()
    auth_token = os.getenv("MEAL_AGENT_MCP_SESSION_TOKEN", "")
    if not isinstance(auth_token, str) or not auth_token or len(auth_token) > 512:
        return None
    return database.get_session_user(auth_token)


@mcp.tool(meta={"permission": "write_low"})
def record_feedback(recipe_name: str, verdict: str) -> Dict[str, Any]:
    """[write_low] 记录吃了/没吃/喜欢/不喜欢反馈。必须提供有效应用登录会话。"""
    user = _authenticate()
    if user is None:
        database.add_mcp_audit_event(None, "record_feedback", "write_low", "unauthorized")
        return {"status": "denied", "reason": "需要有效的应用登录会话"}
    allowed = {"ate", "skipped", "like", "dislike"}
    name = recipe_name.strip() if isinstance(recipe_name, str) else ""
    if not name or len(name) > 120 or not isinstance(verdict, str) or verdict not in allowed:
        database.add_mcp_audit_event(user["id"], "record_feedback", "write_low", "invalid_input")
        return {"status": "denied", "reason": "反馈内容无效"}
    database.add_recipe_feedback(user["id"], name, verdict)
    database.add_mcp_audit_event(user["id"], "record_feedback", "write_low", "success")
    return {"status": "recorded"}


@mcp.tool(meta={"permission": "write_confirm"})
def update_pantry_item(
    name: str, quantity: float, unit: str, confirmation_token: str = "",
) -> Dict[str, Any]:
    """[write_confirm] 修改个人库存。必须提供有效登录会话及 MEAL_AGENT_MCP_CONFIRM_TOKEN。"""
    user = _authenticate()
    if user is None:
        database.add_mcp_audit_event(None, "update_pantry_item", "write_confirm", "unauthorized")
        return {"status": "denied", "reason": "需要有效的应用登录会话"}
    expected = os.getenv("MEAL_AGENT_MCP_CONFIRM_TOKEN", "")
    if not confirmation_token or not expected:
        database.add_mcp_audit_event(user["id"], "update_pantry_item", "write_confirm", "pending_confirmation")
        return {"status": "pending_confirmation", "reason": "库存未修改；需要有效确认令牌"}
    if not isinstance(confirmation_token, str) or len(confirmation_token) > 512 or len(expected) > 512 or not hmac.compare_digest(confirmation_token, expected):
        database.add_mcp_audit_event(user["id"], "update_pantry_item", "write_confirm", "invalid_confirmation")
        return {"status": "denied", "reason": "确认令牌无效，库存未修改"}
    clean_name = name.strip() if isinstance(name, str) else ""
    clean_unit = unit.strip() if isinstance(unit, str) else ""
    try:
        if isinstance(quantity, bool):
            raise ValueError("boolean quantity")
        amount = float(quantity)
    except (TypeError, ValueError):
        amount = 0
    if not clean_name or len(clean_name) > 120 or not clean_unit or len(clean_unit) > 30 or not math.isfinite(amount) or not 0 < amount <= 100000:
        database.add_mcp_audit_event(user["id"], "update_pantry_item", "write_confirm", "invalid_input")
        return {"status": "denied", "reason": "库存信息无效"}
    database.upsert_pantry_item({"name": clean_name, "quantity": amount, "unit": clean_unit, "category": "其他"}, user["id"])
    database.add_mcp_audit_event(user["id"], "update_pantry_item", "write_confirm", "success")
    return {"status": "updated"}


if __name__ == "__main__":
    mcp.run(transport="stdio")
