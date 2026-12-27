"""Validated, dependency-injected tools available to Agent orchestration.

Tool functions do not receive model prompts. The registry exposes explicit
JSON schemas, bounds every model-controlled argument, and converts failures to
small typed errors so callers can decide whether to retry or fall back.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
import math
from typing import Any, Dict, List, Optional

from jsonschema import Draft202012Validator

import database
from agent import GroceryMealAgent
from models import Meal
from skills.environment_context import get_mock_environment
from skills.nutrition_calculator import NutritionCalculator
from skills.shopping_list_optimizer import ShoppingListOptimizer
from skills.price_fetcher import PriceFetcher


class AgentToolError(ValueError):
    """A safe, user-facing tool input or dependency failure."""


TOOL_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "get_pantry": {
        "permission": "read", "description": "读取当前账号的冰箱库存。",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["items"], "properties": {"items": {"type": "array"}}},
    },
    "get_expiring_items": {
        "permission": "read", "description": "读取指定天数内到期的库存。",
        "input_schema": {"type": "object", "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 30}}, "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["items", "days"]},
    },
    "search_recipes": {
        "permission": "read", "description": "按口味、餐次、食材和时间搜索本地菜谱。",
        "input_schema": {"type": "object", "properties": {
            "keyword": {"type": ["string", "null"], "maxLength": 80},
            "taste": {"type": ["string", "null"], "maxLength": 40},
            "meal_type": {"type": ["string", "null"], "maxLength": 20},
            "ingredients": {"type": "array", "items": {"type": "string", "maxLength": 40}, "maxItems": 30},
            "max_minutes": {"type": ["integer", "null"], "minimum": 1, "maximum": 360},
            "limit": {"type": "integer", "minimum": 1, "maximum": 20},
        }, "additionalProperties": False},
        "output_schema": {"type": "array", "items": {"type": "object", "required": ["name", "ingredients", "cook_time_minutes"]}},
    },
    "get_recipe": {
        "permission": "read", "description": "按精确菜名读取公开菜谱详情。",
        "input_schema": {"type": "object", "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 120}}, "required": ["name"], "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["name", "ingredients", "steps"]},
    },
    "get_nutrition": {
        "permission": "read", "description": "估算一组菜谱的营养信息。",
        "input_schema": {"type": "object", "properties": {"recipe_names": {"type": "array", "items": {"type": "string", "maxLength": 120}, "minItems": 1, "maxItems": 50}}, "required": ["recipe_names"], "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["items", "unknown_recipes"]},
    },
    "check_budget": {
        "permission": "read", "description": "按现有模拟参考价估算购物清单并判断是否在预算内。",
        "input_schema": {"type": "object", "properties": {
            "shopping_list": {"type": "object", "additionalProperties": {"type": "string"}},
            "budget": {"type": "number", "minimum": 0},
        }, "required": ["shopping_list", "budget"], "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["estimated_total", "within_budget", "price_source", "known_subtotal", "unknown_items"],
                          "properties": {"within_budget": {"type": ["boolean", "null"]},
                                         "known_subtotal": {"type": "number"}, "unknown_items": {"type": "integer"}}},
    },
    "get_meal_history": {
        "permission": "read", "description": "读取近期已保存菜单中的菜名，不返回购物或账号信息。",
        "input_schema": {"type": "object", "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 90}}, "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["recipe_names", "days"]},
    },
    "get_weather": {
        "permission": "read", "description": "读取本次请求提供的天气；缺失时返回明确标记的模拟天气，不查询位置。",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["source", "temperature_c"]},
    },
    "record_feedback": {
        "permission": "write_low", "description": "按明确提供的菜名记录用户反馈。",
        "input_schema": {"type": "object", "properties": {
            "dish_id": {"type": "string", "minLength": 1, "maxLength": 120},
            "verdict": {"type": "string", "enum": ["ate", "skipped", "like", "dislike"]},
        }, "required": ["dish_id", "verdict"], "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["status"]},
    },
}


@lru_cache(maxsize=None)
def _validator(name: str, direction: str) -> Draft202012Validator:
    return Draft202012Validator(TOOL_DEFINITIONS[name][f"{direction}_schema"])


class AgentToolRegistry:
    def __init__(
        self,
        user_id: Optional[int],
        recipes: Optional[List[Meal]] = None,
        nutrition: Optional[NutritionCalculator] = None,
        shopping_optimizer: Optional[ShoppingListOptimizer] = None,
        weather_context: Optional[Dict[str, Any]] = None,
    ):
        self.user_id = user_id
        self.recipes = recipes if recipes is not None else GroceryMealAgent().recipe_db
        self.nutrition = nutrition or NutritionCalculator()
        self.shopping_optimizer = shopping_optimizer or ShoppingListOptimizer(
            PriceFetcher(persist_cache=False)
        )
        self.weather_context = weather_context or {}
        self.searched_recipe_names: set[str] = set()
        self._functions = {
            "get_pantry": self.get_pantry,
            "get_expiring_items": self.get_expiring_items,
            "search_recipes": self.search_recipes,
            "get_recipe": self.get_recipe,
            "get_nutrition": self.get_nutrition,
            "check_budget": self.check_budget,
            "get_meal_history": self.get_meal_history,
            "get_weather": self.get_weather,
            "record_feedback": self.record_feedback,
        }

    def call(self, name: str, arguments: Dict[str, Any]) -> Any:
        function = self._functions.get(name)
        if function is None:
            raise AgentToolError("未授权的 Agent 工具")
        if not isinstance(arguments, dict):
            raise AgentToolError("工具参数必须是对象")
        error = next(_validator(name, "input").iter_errors(arguments), None)
        if error is not None:
            # 只显示声明中的字段名，不输出参数值或校验器异常正文。
            field = next(iter(error.absolute_path), None)
            allowed = TOOL_DEFINITIONS[name]["input_schema"].get("properties", {})
            label = field if isinstance(field, str) and field in allowed else "字段"
            raise AgentToolError(f"工具参数无效：{label}")
        try:
            result = function(**arguments)
        except TypeError as exc:
            raise AgentToolError("工具参数与 schema 不匹配") from exc
        except AgentToolError:
            raise
        except Exception as exc:
            raise AgentToolError("工具执行失败，请稍后重试") from exc
        if not _validator(name, "output").is_valid(result):
            raise AgentToolError("工具输出不符合契约")
        return result

    def get_pantry(self) -> Dict[str, Any]:
        if self.user_id is None:
            raise AgentToolError("读取库存需要登录账号")
        return {"items": database.list_pantry(self.user_id)}

    def get_expiring_items(self, days: int = 3) -> Dict[str, Any]:
        if type(days) is not int or not 1 <= days <= 30:
            raise AgentToolError("days 必须为1到30的整数")
        items = self.get_pantry()["items"]
        today = date.today()
        cutoff = today + timedelta(days=days)
        expiring = []
        for item in items:
            raw_date = item.get("expiry_date")
            if not raw_date:
                continue
            try:
                expiry = date.fromisoformat(raw_date)
            except (TypeError, ValueError):
                continue
            if today <= expiry <= cutoff:
                expiring.append(item)
        return {"items": expiring, "days": days}

    def search_recipes(
        self,
        taste: Optional[str] = None,
        meal_type: Optional[str] = None,
        ingredients: Optional[List[str]] = None,
        keyword: Optional[str] = None,
        max_minutes: Optional[int] = None,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        if taste is not None and (not isinstance(taste, str) or len(taste) > 40):
            raise AgentToolError("taste 参数无效")
        if meal_type is not None and (not isinstance(meal_type, str) or len(meal_type) > 20):
            raise AgentToolError("meal_type 参数无效")
        if ingredients is not None and (not isinstance(ingredients, list) or len(ingredients) > 30 or any(not isinstance(x, str) or len(x) > 40 for x in ingredients)):
            raise AgentToolError("ingredients 参数无效")
        if keyword is not None and (not isinstance(keyword, str) or not keyword.strip() or len(keyword) > 80):
            raise AgentToolError("keyword 参数无效")
        if max_minutes is not None and (type(max_minutes) is not int or not 1 <= max_minutes <= 360):
            raise AgentToolError("max_minutes 参数无效")
        if type(limit) is not int or not 1 <= limit <= 20:
            raise AgentToolError("limit 必须为1到20的整数")
        terms = list(ingredients or [])
        if keyword:
            terms.append(keyword.strip())
        results = []
        for meal in self.recipes:
            tags = meal.tags if isinstance(meal.tags, dict) else {}
            styles = tags.get("style", [])
            if taste and taste not in styles and taste not in meal.name:
                continue
            types = tags.get("meal_type", [])
            if meal_type and meal_type not in types:
                continue
            if terms and not all(
                term.casefold() in meal.name.casefold()
                or any(term.casefold() in name.casefold() or name.casefold() in term.casefold() for name in meal.ingredients)
                for term in terms
            ):
                continue
            minutes = meal.meta.cook_time_minutes
            if max_minutes is not None and (minutes is None or minutes > max_minutes):
                continue
            results.append({"name": meal.name, "ingredients": meal.ingredients,
                            "cook_time_minutes": minutes, "difficulty": meal.meta.difficulty})
            if len(results) >= limit:
                break
        self.searched_recipe_names.update(item["name"] for item in results)
        return results

    def get_nutrition(self, recipe_names: List[str]) -> Dict[str, Any]:
        if not isinstance(recipe_names, list) or not 1 <= len(recipe_names) <= 50 or any(not isinstance(name, str) or not name.strip() or len(name) > 120 for name in recipe_names):
            raise AgentToolError("recipe_names 必须包含1到50个有效菜名")
        index = {meal.name.casefold(): meal for meal in self.recipes}
        items, unknown = [], []
        for name in recipe_names:
            meal = index.get(name.strip().casefold())
            if meal is None:
                unknown.append(name[:120])
                continue
            items.append({"name": meal.name, "nutrition": self.nutrition.calculate_meal_nutrition(meal).to_dict()})
        return {"items": items, "unknown_recipes": unknown,
                "note": "估算受菜谱用量和本地营养数据完整度影响"}

    def get_recipe(self, name: str) -> Dict[str, Any]:
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise AgentToolError("name 必须为有效菜名")
        meal = next((item for item in self.recipes if item.name.casefold() == name.strip().casefold()), None)
        if meal is None:
            raise AgentToolError("未找到该菜谱")
        return {"name": meal.name, "ingredients": meal.ingredients, "steps": meal.steps,
                "tags": meal.tags, "difficulty": meal.meta.difficulty,
                "cook_time_minutes": meal.meta.cook_time_minutes}

    def check_budget(self, shopping_list: Dict[str, str], budget: float) -> Dict[str, Any]:
        if not isinstance(shopping_list, dict) or len(shopping_list) > 300 or any(not isinstance(k, str) or not isinstance(v, str) for k, v in shopping_list.items()):
            raise AgentToolError("shopping_list 格式无效")
        if isinstance(budget, bool) or not isinstance(budget, (int, float)) or not math.isfinite(budget) or budget < 0:
            raise AgentToolError("budget 必须为非负数字")
        try:
            optimized = self.shopping_optimizer.optimize(shopping_list, float(budget))
            stats = optimized.get("统计", {})
            total = float(stats.get("预估总价", 0))
        except Exception as exc:
            raise AgentToolError("预算估算暂时不可用") from exc
        over = stats.get("是否超支")
        return {"estimated_total": round(total, 2), "budget": float(budget),
                "within_budget": None if over is None else not over,
                "known_subtotal": stats.get("已知小计", 0), "unknown_items": stats.get("未知项目数", 0),
                "price_source": "本地模拟/缓存参考价；总价含粗略估算"}

    def get_meal_history(self, days: int = 30) -> Dict[str, Any]:
        if self.user_id is None:
            raise AgentToolError("读取菜单历史需要登录账号")
        if type(days) is not int or not 1 <= days <= 90:
            raise AgentToolError("days 必须为1到90的整数")
        return {"recipe_names": database.recent_menu_recipe_names(self.user_id, days), "days": days}

    def get_weather(self) -> Dict[str, Any]:
        """优先使用本次请求提供的天气，不主动查询城市或设备位置。"""
        category = self.weather_context.get("weather")
        temperature = self.weather_context.get("temperature_c")
        if (category in ("clear", "cloudy", "rain", "snow", "storm")
                and type(temperature) in (int, float) and math.isfinite(temperature)
                and -80 <= temperature <= 65):
            return {"source": "request_context", "temperature_c": temperature, "category": category}
        return get_mock_environment()

    def record_feedback(self, dish_id: str, verdict: str) -> Dict[str, str]:
        if self.user_id is None:
            raise AgentToolError("记录反馈需要登录账号")
        if not isinstance(dish_id, str) or not dish_id.strip() or len(dish_id) > 120:
            raise AgentToolError("dish_id 必须为有效菜名")
        if verdict not in {"ate", "skipped", "like", "dislike"}:
            raise AgentToolError("verdict 无效")
        database.add_recipe_feedback(self.user_id, dish_id.strip(), verdict)
        return {"status": "recorded"}
