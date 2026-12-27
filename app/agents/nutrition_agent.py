"""Nutrition-analysis agent for menu plans.

Role:
    Estimate nutrition and mark health-goal assessments incomplete when local
    ingredient data is missing; this agent does not provide medical advice.

Related modules:
    menu_graph.py invokes this agent after structural validation.
    skills/nutrition_calculator.py owns the local nutrition database and math.
"""

from __future__ import annotations

from typing import Any, Dict, List

from skills.nutrition_calculator import NutritionCalculator, NutritionInfo


class NutritionAgent:
    def __init__(self, calculator: NutritionCalculator | None = None):
        self.calculator = calculator or NutritionCalculator()

    def run(self, prefs: Any, plans: List[Any], quality_report: Dict[str, Any]) -> Dict[str, Any]:
        calculator = self.calculator
        nutrition_by_day = calculator.calculate_plan_nutrition(plans, prefs.people)
        goal_assessments = []
        if prefs.health_goal in calculator.GOAL_CONFIG:
            for plan in plans:
                unknown_ingredients = calculator.unknown_ingredients(plan, prefs.people)
                if unknown_ingredients:
                    goal_assessments.append({
                        "day": plan.day_index,
                        "goal": prefs.health_goal,
                        "status": "insufficient_data",
                        "unknown_ingredients": unknown_ingredients,
                        "suggestions": [],
                    })
                    continue
                totals = calculator.calculate_day_nutrition(plan, prefs.people)
                total = totals["total"]
                per_person = NutritionInfo(**{key: getattr(total, key) / prefs.people
                                              for key in ("calories", "protein", "carbs", "fat")})
                assessment = calculator.evaluate_by_goal(per_person, prefs.health_goal)
                goal_assessments.append({"day": plan.day_index, **assessment})
        has_unknown_nutrition = any(day["unknown_ingredients"] for day in nutrition_by_day)
        return {
            **quality_report,
            "nutrition_by_day": nutrition_by_day,
            "health_goal": prefs.health_goal,
            "health_goal_assessments": goal_assessments,
            "nutrition_notice": (
                "部分食材缺少本地营养数据，相关营养数值可能偏低；结果仅供饮食规划参考，不构成医疗建议。"
                if has_unknown_nutrition else
                "基于本地食材数据和估算用量，仅供饮食规划参考，不构成医疗建议。"
            ),
        }
