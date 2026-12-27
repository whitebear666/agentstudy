from eval.run_eval import calorie_deviation_summary, check_requirements
from models import DayPlan, Meal, MealSet, UserPrefs
from skills.nutrition_calculator import NutritionCalculator


def test_calorie_deviation_summary_preserves_missing_evidence():
    assert calorie_deviation_summary([]) == {"mean_calorie_deviation": None, "calorie_deviation_days": 0}
    assert calorie_deviation_summary([0, 200]) == {"mean_calorie_deviation": 100, "calorie_deviation_days": 2}


def test_quality_evaluation_detects_known_extreme_calorie_fixture(monkeypatch):
    # 合成营养库用于检验评测器，不代表真实食材或历史基线。
    calculator = NutritionCalculator()
    calculator.nutrition_db = {"测试食材": {"calories": 100, "protein": 1, "carbs": 1,
                                           "fat": 1, "unit_weight": 100}}
    monkeypatch.setattr("eval.run_eval.NutritionCalculator", lambda: calculator)
    meals = [MealSet(Meal("测试餐", {"测试食材": f"{grams}g"}, [], base_servings=1)) for grams in (4584, 3300, 3303)]
    plans = [DayPlan(1, *meals)]
    totals = calculator.calculate_day_nutrition(plans[0])
    assert totals["breakfast"].calories == 4584
    assert totals["total"].calories == 11187
    requirements = ["breakfast_calories_below_1500", "daily_calories_below_5000",
                    "no_single_meal_calories_above_2500_without_warning"]
    assert check_requirements({"must": requirements}, plans, {}, UserPrefs(people=1), None, {}) == {
        key: "fail" for key in requirements
    }


def test_unknown_nutrition_is_not_a_passing_calorie_check():
    meal = MealSet(Meal("未知菜", {"未收录测试食材": "适量"}, []))
    plans = [DayPlan(1, meal, meal, meal)]
    result = check_requirements({"must": ["daily_calories_below_5000"]}, plans, {}, UserPrefs(), None, {})
    assert result["daily_calories_below_5000"] == "unverified"
