from agent import GroceryMealAgent
from models import Meal, UserPrefs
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
