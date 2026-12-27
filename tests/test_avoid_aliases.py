import pytest

from agent import GroceryMealAgent
from app.agents.quality_agent import MenuQualityAgent
from eval.run_eval import check_requirements
from models import DayPlan, Meal, MealSet, UserPrefs
from skills.ingredient_normalizer import matches_avoid


@pytest.mark.parametrize("name,ingredients,avoid,expected", [
    ("西红柿炒蛋", {"鸡蛋": "2个"}, ["番茄"], True),
    ("番茄汤", {"番茄": "2个"}, ["西红柿"], True),
    ("土豆炖肉", {"瘦猪肉": "100g"}, ["猪肉"], True),
    ("清炒白菜", {"白菜": "200g"}, ["番茄", ""], False),
    ("清炒白菜", {"白菜": "200g"}, [], False),
])
def test_avoid_aliases(name, ingredients, avoid, expected):
    assert matches_avoid(name, ingredients, avoid) is expected


def test_filter_quality_and_evaluation_agree_on_alias():
    meal = Meal("炒蛋", {"西红柿": "1个"}, ["炒熟"])
    agent = GroceryMealAgent()
    agent.recipe_db = [meal]
    prefs = UserPrefs(days=1, avoid=["番茄"])
    assert agent._filter_recipes(prefs.avoid) == []
    ms = MealSet(meal)
    plans = [DayPlan(1, ms, ms, ms)]
    with pytest.raises(ValueError, match="忌口"):
        MenuQualityAgent().run(prefs, plans, {})
    result = check_requirements({"must": ["no_dish_or_ingredient_contains_any_avoid_term"]},
                                plans, {}, prefs, None, {})
    assert result["no_dish_or_ingredient_contains_any_avoid_term"] == "fail"
