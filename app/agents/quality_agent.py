"""Structured menu quality agent.

Role:
    Validate planner output before analysis or persistence.

Related modules:
    menu_graph.py schedules this agent after the existing GroceryMealAgent.
    models.py defines the DayPlan and Meal structures being checked.
"""

from __future__ import annotations

from typing import Any, Dict, List

from skills.meal_classifier import MealClassifierSkill
from skills.ingredient_normalizer import matches_avoid


class MenuQualityAgent:
    """Deterministic structural checks for generated meal plans."""

    def run(self, prefs: Any, plans: List[Any], shopping: Dict[str, str]) -> Dict[str, Any]:
        classifier = MealClassifierSkill()
        expected_days = int(prefs.days)
        if len(plans) != expected_days:
            raise ValueError(f"菜单天数校验失败：期望 {expected_days} 天，实际 {len(plans)} 天")
        indexes = [plan.day_index for plan in plans]
        avoid = [str(term).strip() for term in (prefs.avoid or []) if str(term).strip()]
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
                style_key = {"早餐": "breakfast_style", "午餐": "lunch_style", "晚餐": "dinner_style"}[meal_name]
                style = getattr(prefs, style_key, None) or prefs.cuisine
                if mealset is None or not any(
                    getattr(mealset, part, None) is not None
                    for part in ("main", "side", "staple", "soup")
                ):
                    raise ValueError(f"第{plan.day_index}天{meal_name}没有可用菜品")
                for meal in (mealset.main, mealset.side, mealset.staple, mealset.soup, *mealset.extras):
                    if meal is None:
                        continue
                    if matches_avoid(meal.name, meal.ingredients, avoid):
                        raise ValueError("菜单包含忌口食材")
                    if "清淡" in (style or "") and meal.tags.get("spicy") in {"medium", "hot"}:
                        raise ValueError(f"清淡餐次包含已知中辣或重辣菜品：{meal.name}")
                    if not meal.name.strip() or not meal.ingredients or not meal.steps:
                        raise ValueError(f"菜品信息不完整：{meal.name or '未命名菜品'}")
                    if any(
                        not str(name).strip() or not str(quantity).strip()
                        for name, quantity in meal.ingredients.items()
                    ):
                        raise ValueError(f"菜品食材或用量为空：{meal.name}")

                if meal_name != "早餐" and (prefs.meat_count is not None or prefs.vegetable_count is not None):
                    dishes = [meal for meal in (mealset.main, mealset.side, *mealset.extras) if meal]
                    meat_count = sum(classifier.classify(meal.name, meal.ingredients, meal.tags).is_protein for meal in dishes)
                    vegetable_count = sum(classifier.classify(meal.name, meal.ingredients, meal.tags).is_veg for meal in dishes)
                    if prefs.dish_count is not None and len(dishes) != prefs.dish_count:
                        raise ValueError(
                            f"第{plan.day_index}天{meal_name}菜数不符：期望 {prefs.dish_count}，实际 {len(dishes)}"
                        )
                    if prefs.meat_count is not None and meat_count != prefs.meat_count:
                        raise ValueError(
                            f"第{plan.day_index}天{meal_name}荤菜数不符：期望 {prefs.meat_count}，实际 {meat_count}"
                        )
                    if prefs.vegetable_count is not None and vegetable_count != prefs.vegetable_count:
                        raise ValueError(
                            f"第{plan.day_index}天{meal_name}素菜数不符：期望 {prefs.vegetable_count}，实际 {vegetable_count}；"
                            f"菜品分类={[(meal.name, classifier.classify(meal.name, meal.ingredients, meal.tags)) for meal in dishes]}"
                        )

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
