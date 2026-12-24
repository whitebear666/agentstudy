import json

import pytest

from agent import GroceryMealAgent
from skills.meal_classifier import MealClassifierSkill
from skills.recipe_quality import clean_recipe_object


def test_model_tags_feed_planner_without_overwriting_original(tmp_path, monkeypatch):
    source = {"name": "测试菜", "ingredients": {"白菜": "100g"}, "steps": ["煮熟"],
              "tags": {"spicy": "hot"}, "quality_tag_status": "model",
              "quality_tags": {"spicy_level": 0, "meal_types": ["dinner"],
                               "diet_type": "meat", "dish_role": ["main"]}}
    path = tmp_path / "recipes.json"
    path.write_text(json.dumps([source], ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("MEAL_AGENT_RECIPE_FILE", str(path))
    agent = GroceryMealAgent()
    meal = agent.recipe_db[0]
    assert meal.tags["spicy"] == "hot"
    assert meal.tags["meal_type"] == ["dinner"]
    assert MealClassifierSkill().classify(meal.name, meal.ingredients, meal.tags).is_protein
    assert source["tags"]["spicy"] == "hot"


def test_rule_fallback_does_not_override_legacy_tags():
    source = {"name": "测试菜", "ingredients": {"白菜": "100g"}, "steps": ["煮熟"],
              "quality_tag_status": "rule_fallback", "quality_tags": {"spicy_level": 3}}
    assert "quality_source" not in clean_recipe_object(source)["tags"]


def test_invalid_explicit_recipe_file_fails_instead_of_silently_falling_back(tmp_path, monkeypatch):
    path = tmp_path / "invalid.json"
    path.write_text("[]", encoding="utf-8")
    monkeypatch.setenv("MEAL_AGENT_RECIPE_FILE", str(path))
    with pytest.raises(ValueError, match="配置的菜谱文件"):
        GroceryMealAgent()
