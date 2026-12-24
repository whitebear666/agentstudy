"""Optional LLM ranking proposal for the deterministic menu composer."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from app.agent.loop import AgentToolLoop
from app.agent.tools import AgentToolRegistry


class MenuProposalError(ValueError):
    def __init__(self, error_type: str, trace: List[Dict[str, Any]]):
        self.error_type = error_type
        self.trace = trace
        super().__init__("菜单候选建议失败")


def safe_today_status(status: Any) -> Dict[str, Any]:
    """Only send bounded, recognized context fields to the model provider."""
    if not isinstance(status, dict):
        return {}
    result = {}
    allowed = {"energy": {"low", "normal", "high"}, "appetite": {"light", "normal", "hearty"},
               "weather": {"clear", "cloudy", "rain", "snow", "storm"}}
    for key, values in allowed.items():
        if isinstance(status.get(key), str) and status[key] in values:
            result[key] = status[key]
    for key, low, high in (("time_limit", 1, 1440), ("temperature_c", -80, 65)):
        value = status.get(key)
        if type(value) in (int, float) and low <= value <= high:
            result[key] = value
    env = status.get("environment")
    if isinstance(env, dict):
        clean = {}
        for key, low, high in (("temperature_c", -80, 65), ("humidity_percent", 0, 100)):
            value = env.get(key)
            if type(value) in (int, float) and low <= value <= high:
                clean[key] = value
        if env.get("air_quality") in ("good", "moderate", "poor"):
            clean["air_quality"] = env["air_quality"]
        if clean:
            result["environment"] = clean
    return result


def propose_recipe_rankings(agent: Any, prefs: Any, client: Any, validation_feedback: str | None = None) -> Tuple[Dict[str, List[str]], List[Dict[str, Any]]]:
    """Ask the model to rank catalog names; local filters remain authoritative."""
    registry = AgentToolRegistry(user_id=None, recipes=agent.recipe_db)
    registry.searched_recipe_names.clear()
    safe_status = prefs.today_status if isinstance(prefs.today_status, dict) else {}
    context = {
        "cuisine": prefs.cuisine,
        "breakfast_style": prefs.breakfast_style,
        "lunch_style": prefs.lunch_style,
        "dinner_style": prefs.dinner_style,
        "health_goal": prefs.health_goal,
        "today_status": safe_today_status(safe_status),
    }
    if validation_feedback:
        # Do not send raw validation errors: they can contain private recipe text.
        context["previous_validation"] = "结构校验未通过，请重新排序以满足餐次数量和荤素约束"
    task = (
        "为菜单候选菜谱排序。先调用 search_recipes，分别查询 breakfast、dinner（午餐可复用 dinner）餐次，"
        "可按口味或菜系再搜索。最终必须只返回 JSON："
        "{\"rankings\":{\"breakfast\":[菜名],\"lunch\":[菜名],\"dinner\":[菜名]}}。"
        "列表按推荐优先级排列，只能使用工具实际返回的菜名，不得编造。"
        "最多每类20个，优先符合当前状态与时间；最终本地规则还会检查忌口、餐次和菜单结构。"
        "当前偏好上下文：" + json.dumps(context, ensure_ascii=False)
    )
    loop = AgentToolLoop(
        client, registry, allowed_tools=["search_recipes"], max_steps=4,
        max_total_tokens=2500, timeout_seconds=35,
    )
    try:
        result = loop.run(task)
    except Exception as exc:
        raise MenuProposalError(type(exc).__name__, loop.last_trace) from None
    if not any(step.get("node") == "tool_call" and step.get("status") == "ok" for step in result.trace):
        raise MenuProposalError("PermissionError", result.trace)
    try:
        response = json.loads(result.answer)
    except (TypeError, json.JSONDecodeError) as exc:
        raise MenuProposalError(type(exc).__name__, result.trace) from None
    raw_rankings = response.get("rankings") if isinstance(response, dict) else None
    if not isinstance(raw_rankings, dict):
        raise MenuProposalError("ValueError", result.trace)

    allowed_names = registry.searched_recipe_names.intersection(
        meal.name for meal in agent._filter_recipes(prefs.avoid)
    )
    rankings: Dict[str, List[str]] = {}
    for meal_type in ("breakfast", "lunch", "dinner"):
        values = raw_rankings.get(meal_type, [])
        if not isinstance(values, list):
            continue
        rankings[meal_type] = list(dict.fromkeys(
            name for name in values[:20] if isinstance(name, str) and name in allowed_names
        ))
    if not any(rankings.values()):
        raise MenuProposalError("ValueError", result.trace)
    return rankings, result.trace
