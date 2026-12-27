"""Optional LLM ranking proposal for the deterministic menu composer."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from app.agent.graph_loop import GraphAgentToolLoop as AgentToolLoop
from app.agent.tools import AgentToolRegistry
from skills.meal_classifier import MealClassifierSkill


def menu_loop_limits() -> Dict[str, Any]:
    """菜单预算不能放宽外层请求预算。"""
    from llm_qwen import get_config_value

    try:
        tokens = int(get_config_value("MEAL_AGENT_MENU_MAX_TOKENS", "8000"))
        seconds = float(get_config_value("MEAL_AGENT_MENU_TIMEOUT_SECONDS", "35"))
        steps = int(get_config_value("MEAL_AGENT_MENU_MAX_TOOL_STEPS", "4"))
    except (ValueError, TypeError):
        raise ValueError("菜单工具预算配置无效") from None
    if not (512 <= tokens <= 100000 and 1 <= seconds <= 600 and 1 <= steps <= 10):
        raise ValueError("菜单工具预算配置超出允许范围")
    return {"max_total_tokens": tokens, "timeout_seconds": seconds, "max_steps": steps}


class MenuProposalError(ValueError):
    def __init__(self, error_type: str, trace: List[Dict[str, Any]]):
        self.error_type = error_type
        self.trace = trace
        super().__init__("菜单候选建议失败")


class MenuRankingRegistry(AgentToolRegistry):
    """排序只返回公开菜名、时长和分类，不发送完整食材。"""

    def call(self, name, arguments):
        previously_seen = set(self.searched_recipe_names)
        result = super().call(name, arguments)
        if name == "search_recipes":
            if not arguments.get("meal_type") and not any(arguments.get(k) for k in ("keyword", "taste", "ingredients", "max_minutes")):
                limit = min(10, arguments.get("limit", 10))
                breakfast = super().call(name, {"meal_type": "breakfast", "limit": max(1, limit // 2)})
                dinner = super().call(name, {"meal_type": "dinner", "limit": limit})
                result = list({item["name"]: item for item in [*breakfast, *dinner]}.values())[:limit]
            result = result[:10]
            self.searched_recipe_names = previously_seen | {item["name"] for item in result}
            meals = {meal.name: meal for meal in self.recipes}
            classifier = MealClassifierSkill()
            summaries = []
            for item in result:
                meal = meals[item["name"]]
                features = classifier.classify(meal.name, meal.ingredients, meal.tags)
                summaries.append({"name": meal.name, "cook_time_minutes": item.get("cook_time_minutes"),
                                  "is_protein": features.is_protein, "is_veg": features.is_veg,
                                  "is_staple": features.is_staple, "is_soup": features.is_soup})
            return summaries
        return result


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


def safe_preference_context(prefs: Any) -> Dict[str, Any]:
    """Free-text preferences stay local; only known categories leave the app."""
    cuisines = {"家常", "清淡", "川菜", "粤菜", "川湘", "清爽"}
    styles = cuisines | {"粥", "面", "少油", "少主食", "要肉", "快手", "微辣"}
    goals = {"减脂", "增肌", "维持", "增重", "普通"}
    fields = {"cuisine": cuisines, "breakfast_style": styles, "lunch_style": styles,
              "dinner_style": styles, "health_goal": goals}
    context = {key: value for key, allowed in fields.items()
               if isinstance(value := getattr(prefs, key, None), str) and value in allowed}
    for key in ("dish_count", "meat_count", "vegetable_count"):
        value = getattr(prefs, key, None)
        if type(value) is int and 0 <= value <= 6:
            context[key] = value
    context["today_status"] = safe_today_status(prefs.today_status)
    return context


def safe_validation_feedback(error: str, prefs: Any) -> Dict[str, Any]:
    """Describe constraint failures without forwarding exception text or dish names."""
    if error.startswith("预算校验未通过"):
        return {"reason": "budget", "action": "优先选择成本较低的菜品"}
    if "忌口" in error:
        return {"reason": "restriction", "action": "更换候选菜品，由本地再次检查忌口"}
    result = {"reason": "structure", "action": "重新选择餐次候选，满足本地数量要求"}
    for key in ("dish_count", "meat_count", "vegetable_count"):
        value = getattr(prefs, key, None)
        if type(value) is int and 0 <= value <= 6:
            result[key] = value
    return result


def propose_recipe_rankings(agent: Any, prefs: Any, client: Any, validation_feedback: str | None = None,
                            loop_class=None) -> Tuple[Dict[str, List[str]], List[Dict[str, Any]]]:
    """Ask the model to rank catalog names; local filters remain authoritative."""
    # Custom recipes can contain private names and ingredients. Keep them local.
    public_recipes = [meal for meal in agent.recipe_db if meal.tags.get("source") != "custom"]
    registry = MenuRankingRegistry(user_id=None, recipes=public_recipes,
                                   weather_context=safe_today_status(prefs.today_status))
    registry.searched_recipe_names.clear()
    context = safe_preference_context(prefs)
    if validation_feedback:
        # Do not send raw validation errors: they can contain private recipe text.
        context["previous_validation"] = safe_validation_feedback(validation_feedback, prefs)
    task = (
        "按餐次提出菜单候选方案。先调用 search_recipes 一次，limit=10，不设筛选，"
        "可将同一菜名用于多个餐次；若确有必要再搜索一次。最终必须只返回 JSON："
        "{\"rankings\":{\"breakfast\":[菜名],\"lunch\":[菜名],\"dinner\":[菜名]}}。"
        "可另返回 days 对象，键为从1开始的日期序号，值含 breakfast/lunch/dinner 菜名数组，"
        "例如 {\"days\":{\"1\":{\"dinner\":[菜名]}}}；每餐先列拟选，再列备选。"
        "结合荤素分类和数量约束安排主菜、配菜及主食；"
        "列表按推荐优先级排列，只能使用工具实际返回的菜名，不得编造。"
        "如需要可调用 get_weather 读取本次天气；模拟天气不能视为实时天气。"
        "每次搜索 limit 不超过10；最多每类10个，优先符合当前状态与时间；最终本地规则还会检查忌口、餐次和菜单结构。"
        "当前偏好上下文：" + json.dumps(context, ensure_ascii=False)
    )
    loop = (loop_class or AgentToolLoop)(
        client, registry, allowed_tools=["search_recipes", "get_weather"], **menu_loop_limits(),
    )
    try:
        result = loop.run(task)
    except Exception as exc:
        reasons = {"Agent 达到本轮 token 预算": "TokenBudgetExceeded",
                   "Agent 达到本轮时间预算": "TimeBudgetExceeded",
                   "模型没有在允许步数内完成任务": "StepLimitExceeded",
                   "模型请求了未授权工具": "UnauthorizedTool",
                   "模型工具决策不是有效 JSON": "InvalidJson",
                   "模型工具决策格式无效": "InvalidDecision",
                   "工具参数与 schema 不匹配": "InvalidToolArguments",
                   "模型超过工具调用次数限制": "StepLimitExceeded"}
        trace_reason = next((step.get("error_type") for step in reversed(loop.last_trace)
                             if step.get("status") == "error" and step.get("error_type")), None)
        reason = reasons.get(str(exc), trace_reason or type(exc).__name__)
        raise MenuProposalError(reason, loop.last_trace) from None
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
    days = response.get("days", {})
    if isinstance(days, dict):
        for day in range(1, min(14, int(prefs.days)) + 1):
            proposed = days.get(str(day), {})
            if not isinstance(proposed, dict):
                continue
            for kind in ("breakfast", "lunch", "dinner"):
                values = proposed.get(kind)
                if isinstance(values, list):
                    names = list(dict.fromkeys(name for name in values[:20]
                                               if isinstance(name, str) and name in allowed_names))
                    if names:
                        rankings[f"{day}:{kind}"] = names
    if not any(rankings.values()):
        raise MenuProposalError("ValueError", result.trace)
    return rankings, result.trace
