import json

from agent import GroceryMealAgent
from app.agents.menu_proposal import MenuRankingRegistry, propose_recipe_rankings
from models import Meal, UserPrefs


def test_ranking_search_returns_only_visible_names_and_time():
    agent = GroceryMealAgent(seed=42)
    registry = MenuRankingRegistry(user_id=None, recipes=agent.recipe_db)
    result = registry.call("search_recipes", {"limit": 6})
    assert 0 < len(result) <= 6
    assert all(set(item) == {"name", "cook_time_minutes", "is_protein", "is_veg", "is_staple", "is_soup"} for item in result)
    assert registry.searched_recipe_names == {item["name"] for item in result}


def test_model_ranking_never_searches_private_recipes(monkeypatch):
    from app.agent.loop import AgentLoopResult

    agent = GroceryMealAgent(seed=42)
    agent.recipe_db.append(Meal("私人秘方", {"私密食材": "2个"}, ["蒸熟"], tags={"source": "custom"}))
    seen = []

    class Loop:
        def __init__(self, client, registry, **kwargs):
            self.registry = registry

        def run(self, task):
            results = self.registry.call("search_recipes", {"limit": 10})
            seen.extend(item["name"] for item in results)
            return AgentLoopResult(json.dumps({"rankings": {"dinner": ["私人秘方", seen[0]]}}, ensure_ascii=False),
                                   [{"node": "tool_call", "status": "ok"}])

    monkeypatch.setattr("app.agents.menu_proposal.AgentToolLoop", Loop)
    rankings, _ = propose_recipe_rankings(agent, UserPrefs(), object())
    assert "私人秘方" not in seen
    assert "私人秘方" not in rankings["dinner"]
