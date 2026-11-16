"""Structured menu quality agent.

Role:
    Validate planner output before analysis or persistence.

Related modules:
    menu_graph.py schedules this agent after the existing GroceryMealAgent.
    models.py defines the DayPlan and Meal structures being checked.
"""

from __future__ import annotations

from typing import Any, Dict, List


class MenuQualityAgent:
    """Deterministic structural checks for generated meal plans."""

    def run(self, prefs: Any, plans: List[Any], shopping: Dict[str, str]) -> Dict[str, Any]:
        expected_days = int(prefs.days)
        if len(plans) != expected_days:
            raise ValueError(f"菜单天数校验失败：期望 {expected_days} 天，实际 {len(plans)} 天")
        indexes = [plan.day_index for plan in plans]
        if len(set(indexes)) != len(indexes):
            raise ValueError("菜单包含重复的日期序号")
        if sorted(indexes) != list(range(1, expected_days + 1)):
            raise ValueError("菜单日期序号必须从第1天连续排列")

        for plan in plans:
            for meal_name, mealset in (
                ("早餐", plan.breakfast),
                ("午餐", plan.lunch),
                ("晚餐", plan.dinner),
            ):
                if mealset is None or not any(
                    getattr(mealset, part, None) is not None
                    for part in ("main", "side", "staple", "soup")
                ):
                    raise ValueError(f"第{plan.day_index}天{meal_name}没有可用菜品")
                for meal in (mealset.main, mealset.side, mealset.staple, mealset.soup):
                    if meal is None:
                        continue
                    if not meal.name.strip() or not meal.ingredients or not meal.steps:
                        raise ValueError(f"菜品信息不完整：{meal.name or '未命名菜品'}")
                    if any(
                        not str(name).strip() or not str(quantity).strip()
                        for name, quantity in meal.ingredients.items()
                    ):
                        raise ValueError(f"菜品食材或用量为空：{meal.name}")

        if not isinstance(shopping, dict) or any(
            not isinstance(name, str) or not name.strip()
            or not isinstance(quantity, str) or not quantity.strip()
            for name, quantity in shopping.items()
        ):
            raise ValueError("购物清单结构校验失败")
        return {
            "valid": True,
            "planned_days": len(plans),
            "shopping_item_count": len(shopping),
            "budget": prefs.budget,
            "budget_status": "未核价，不能保证不超预算" if prefs.budget is not None else "未设置预算",
        }
