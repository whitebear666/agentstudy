import json

from agent import GroceryMealAgent
from models import UserPrefs


def test_explicit_empty_pantry_does_not_read_legacy_fridge(tmp_path):
    fridge = tmp_path / "fridge.json"
    fridge.write_text(json.dumps({"items": ["鸡蛋", "西红柿"]}, ensure_ascii=False), encoding="utf-8")
    agent = GroceryMealAgent(seed=42)
    _, shopping = agent.plan(UserPrefs(people=2, days=1), fridge_path=str(fridge), pantry_data={})
    assert "鸡蛋" in shopping or "西红柿" in shopping
    reference = GroceryMealAgent(seed=42).plan(UserPrefs(people=2, days=1),
                                               fridge_path=str(tmp_path / "missing.json"), pantry_data={})
    assert shopping == reference[1]
