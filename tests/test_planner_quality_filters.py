from agent import GroceryMealAgent
import pytest

from app.agents.quality_agent import MenuQualityAgent
from models import DayPlan, Meal, MealSet, UserPrefs
from skills.ingredient_normalizer import normalize_shopping


def test_light_style_excludes_known_spicy_without_inventing_unknown_labels():
    agent = GroceryMealAgent(seed=42)
    meals = [Meal("测试中辣", {}, []), Meal("测试微辣", {}, []), Meal("测试未知", {}, [])]
    agent.recipe_meta.update({m.name: {"spicy": level} for m, level in
                              zip(meals, ("medium", "mild", "unknown"))})
    assert agent._filter_known_spicy(meals, "清淡") == meals[1:]
    assert agent._filter_known_spicy(meals, "川菜") == meals


def test_planner_returns_normalized_shopping():
    _, shopping = GroceryMealAgent(seed=42).plan(UserPrefs(people=4, days=3), pantry_data={})
    assert shopping == normalize_shopping(shopping)
    assert "清水" not in shopping and "水" not in shopping


def test_final_quality_check_rejects_known_spicy_light_meal():
    mild = Meal("蒸蛋", {"鸡蛋": "2个"}, ["蒸熟"], tags={"spicy": "none"})
    hot = Meal("水煮肉片", {"猪肉": "200g"}, ["煮熟"], tags={"spicy": "medium"})
    plans = [DayPlan(1, MealSet(mild), MealSet(mild), MealSet(hot))]
    prefs = UserPrefs(days=1, dinner_style="清淡")
    with pytest.raises(ValueError, match="清淡餐次"):
        MenuQualityAgent().run(prefs, plans, {})
    hot.tags["spicy"] = "unknown"
    assert MenuQualityAgent().run(prefs, plans, {})["valid"]
    hot.tags["spicy"] = "hot"
    prefs.dinner_style = "川菜"
    assert MenuQualityAgent().run(prefs, plans, {})["valid"]
