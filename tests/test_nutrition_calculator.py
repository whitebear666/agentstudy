from models import DayPlan, Meal, MealSet
from skills.nutrition_calculator import NutritionCalculator


def test_partial_source_never_claims_complete_nutrition():
    calculator = NutritionCalculator()
    meal = Meal("部分菜谱", {"鸡蛋": "2个"}, ["煮熟"], base_servings=2, quantities_partial=True)
    mealset = MealSet(main=meal)
    plan = DayPlan(day_index=1, breakfast=mealset, lunch=mealset, dinner=mealset)
    assert "部分菜谱（用量仅部分核实）" in calculator.unknown_ingredients(plan, 2)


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


def test_unknown_units_and_missing_unit_weight_are_reported_not_guessed():
    calculator = NutritionCalculator()
    calculator.nutrition_db = {
        "鸡蛋": {"calories": 155, "protein": 13, "carbs": 1.1, "fat": 11, "unit_weight": 50},
        "自制食材": {"calories": 100, "protein": 2, "carbs": 5, "fat": 3},
    }
    meal = Meal("数据不足菜", {"鸡蛋": "适量", "自制食材": "1份"}, ["混合"])
    plan = DayPlan(day_index=1, breakfast=MealSet(main=meal), lunch=MealSet(main=meal), dinner=MealSet(main=meal))

    assert calculator.calculate_meal_nutrition(meal).calories == 0
    assert calculator.unknown_ingredients(plan) == ["鸡蛋", "自制食材"]


def test_known_weight_units_are_converted_without_defaulting_to_one_serving():
    calculator = NutritionCalculator()
    calculator.nutrition_db = {
        "鸡蛋": {"calories": 155, "protein": 13, "carbs": 1.1, "fat": 11, "unit": "个", "unit_weight": 50},
    }
    meal = Meal("鸡蛋", {"鸡蛋": "2个"}, ["煮熟"])

    assert calculator.calculate_meal_nutrition(meal).calories == 155


def test_piece_weight_and_nutrient_basis_are_distinct():
    calculator = NutritionCalculator()
    egg = Meal("鸡蛋", {"鸡蛋": "1个"}, [])
    weighed = Meal("鸡蛋", {"鸡蛋": "50g"}, [])
    assert calculator.calculate_meal_nutrition(egg).calories == 77.5
    assert calculator.calculate_meal_nutrition(weighed).calories == 77.5
    assert calculator._quantity_ratio({"unit": "个", "unit_weight": 60}, 1, "个") == 0.6
    assert calculator._quantity_ratio({"unit": "ml", "unit_weight": 100}, 100, "g") is None
    assert calculator._quantity_ratio({"unit": "g", "unit_weight": 100}, 1, "根") is None


def test_planned_nutrition_scales_known_servings_and_reports_unknown():
    calculator = NutritionCalculator()
    meal = Meal("蒸蛋", {"鸡蛋": "2个"}, ["蒸熟"], base_servings=2)
    mealset = MealSet(meal)
    day = DayPlan(1, mealset, mealset, mealset)
    assert calculator.calculate_day_nutrition(day, 4)["total"].calories == 930
    assert calculator.unknown_ingredients(day, 4) == []
    meal.base_servings = None
    assert calculator.calculate_day_nutrition(day, 4)["total"].calories == 0
    assert calculator.unknown_ingredients(day, 4) == ["蒸蛋（基准人数未知）"]


def test_markdown_uses_planned_servings_and_per_person_goal():
    calculator = NutritionCalculator()
    meal = Meal("蒸蛋", {"鸡蛋": "2个"}, ["蒸熟"], base_servings=2)
    mealset = MealSet(meal)
    day = DayPlan(1, mealset, mealset, mealset)
    report = calculator.render_nutrition_markdown([day], "减脂", people=4)
    assert "930" in report
    assert "目标评估：数据不足" not in report
    meal.base_servings = None
    assert "目标评估：数据不足" in calculator.render_nutrition_markdown([day], "减脂", people=4)
