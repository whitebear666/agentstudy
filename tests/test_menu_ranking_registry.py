from agent import GroceryMealAgent
from app.agents.menu_proposal import MenuRankingRegistry


def test_ranking_search_returns_only_visible_names_and_time():
    agent = GroceryMealAgent(seed=42)
    registry = MenuRankingRegistry(user_id=None, recipes=agent.recipe_db)
    result = registry.call("search_recipes", {"limit": 6})
    assert 0 < len(result) <= 6
    assert all(set(item) == {"name", "cook_time_minutes"} for item in result)
    assert registry.searched_recipe_names == {item["name"] for item in result}
