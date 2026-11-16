from models import DayPlan, Meal, MealSet
from skills.nutrition_calculator import NutritionCalculator


def test_markdown_report_does_not_claim_health_goal_passes_with_unknown_food():
    calculator = NutritionCalculator()
    calculator.nutrition_db = {}
    meal = Meal("家常菜", {"家传食材": "100g"}, ["炒熟"])
    mealset = MealSet(main=meal)
    plan = DayPlan(day_index=1, breakfast=mealset, lunch=mealset, dinner=mealset)

    report = calculator.render_nutrition_markdown([plan], "减脂")

    assert "营养库未收录：家传食材" in report
    assert "目标评估：数据不足" in report
    assert "热量状态" not in report


def test_ambiguous_short_ingredient_name_is_not_guessed():
    calculator = NutritionCalculator()
    calculator.nutrition_db = {
        "牛肉": {"calories": 250, "protein": 20, "carbs": 0, "fat": 15, "unit_weight": 100},
        "牛奶": {"calories": 60, "protein": 3, "carbs": 5, "fat": 3.5, "unit_weight": 100},
    }
    meal = Meal("含泛称食材的菜", {"牛": "100g"}, ["烹饪"])
    mealset = MealSet(main=meal)
    plan = DayPlan(day_index=1, breakfast=mealset, lunch=mealset, dinner=mealset)

    assert calculator.unknown_ingredients(plan) == ["牛"]
    assert calculator.calculate_meal_nutrition(meal).calories == 0
