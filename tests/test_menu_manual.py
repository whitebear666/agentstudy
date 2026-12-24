from unittest.mock import patch

import pytest

from agent import GroceryMealAgent
from app.agents.menu_graph import run_menu_graph
from app.agents.menu_manual import run_manual_menu
from models import UserPrefs


def test_manual_and_graph_share_deterministic_results():
    prefs = UserPrefs(people=2, days=1, avoid=["香菜"])
    manual, graph = GroceryMealAgent(seed=42), GroceryMealAgent(seed=42)
    a = run_manual_menu(manual, prefs)
    b = run_menu_graph(graph, prefs, save_output=False, enable_llm_proposal=False)
    assert a == b
    assert [s["node"] for s in manual.last_execution_trace] == [s["node"] for s in graph.last_execution_trace]
    assert manual.last_proposal_status == graph.last_proposal_status == "disabled"


@pytest.mark.parametrize("runner", [run_manual_menu, run_menu_graph])
def test_orchestrators_retry_invalid_plan(runner):
    import app.agents.menu_graph as graph
    original = graph.MenuQualityAgent.run
    calls = 0

    def validate(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ValueError("测试")
        return original(self, *args, **kwargs)

    with patch.object(graph.MenuQualityAgent, "run", validate):
        agent = GroceryMealAgent(seed=42)
        runner(agent, UserPrefs(people=1, days=1), save_output=False, enable_llm_proposal=False)
    nodes = [s["node"] for s in agent.last_execution_trace]
    assert nodes.count("generate_plan") == 2
    assert "prepare_retry" in nodes
