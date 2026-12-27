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


@pytest.mark.parametrize("runner", [run_manual_menu, run_menu_graph])
def test_model_quality_failure_falls_back_to_local(runner, monkeypatch):
    monkeypatch.setenv("MEAL_AGENT_PLAN_RETRIES", "0")
    monkeypatch.setattr("llm_qwen.get_qwen_client", lambda: object())
    monkeypatch.setattr("app.agents.menu_proposal.propose_recipe_rankings",
                        lambda *args, **kwargs: ({"dinner": ["测试"]}, []))

    class FailingProposalAgent(GroceryMealAgent):
        def plan(self, prefs, pantry_data=None, retry_index=0, candidate_rankings=None):
            if candidate_rankings:
                return [], {}
            return super().plan(prefs, pantry_data=pantry_data, retry_index=retry_index,
                                candidate_rankings=candidate_rankings)

    agent = FailingProposalAgent(seed=42)
    plans, _ = runner(agent, UserPrefs(people=2, days=1), save_output=False,
                      pantry_data={}, enable_llm_proposal=True)
    assert len(plans) == 1
    assert agent.last_proposal_status == "fallback"
    assert "local_fallback" in [step["node"] for step in agent.last_execution_trace]


def test_invalid_retry_configuration_is_rejected(monkeypatch):
    monkeypatch.setenv("MEAL_AGENT_PLAN_RETRIES", "99")
    with pytest.raises(ValueError, match="重试次数"):
        run_manual_menu(GroceryMealAgent(), UserPrefs(days=1))


@pytest.mark.parametrize("runner", [run_manual_menu, run_menu_graph])
def test_composer_value_error_with_model_ranking_falls_back(runner, monkeypatch):
    monkeypatch.setenv("MEAL_AGENT_PLAN_RETRIES", "0")
    monkeypatch.setattr("llm_qwen.get_qwen_client", lambda: object())
    monkeypatch.setattr("app.agents.menu_proposal.propose_recipe_rankings",
                        lambda *args, **kwargs: ({"dinner": ["测试"]}, []))

    class Agent(GroceryMealAgent):
        def plan(self, prefs, **kwargs):
            if kwargs.get("candidate_rankings"):
                raise ValueError("private candidate details")
            return super().plan(prefs, **kwargs)

    agent = Agent(seed=42)
    plans, _ = runner(agent, UserPrefs(days=1), save_output=False, pantry_data={}, enable_llm_proposal=True)
    assert len(plans) == 1
    assert agent.last_proposal_status == "fallback"
    assert "private candidate details" not in str(agent.last_execution_trace)


@pytest.mark.parametrize("runner", [run_manual_menu, run_menu_graph])
def test_local_composer_error_is_not_hidden(runner):
    class Agent(GroceryMealAgent):
        def plan(self, prefs, **kwargs):
            raise ValueError("local failure")

    with pytest.raises(ValueError, match="local failure"):
        runner(Agent(), UserPrefs(days=1), save_output=False, pantry_data={})


@pytest.mark.parametrize("runner", [run_manual_menu, run_menu_graph])
def test_known_budget_overrun_retries_then_falls_back(runner, monkeypatch):
    monkeypatch.setenv("MEAL_AGENT_PLAN_RETRIES", "0")
    monkeypatch.setattr("llm_qwen.get_qwen_client", lambda: object())
    monkeypatch.setattr("app.agents.menu_proposal.propose_recipe_rankings",
                        lambda *args, **kwargs: ({"dinner": ["测试"]}, []))

    class Optimizer:
        calls = 0

        def optimize(self, shopping, budget):
            self.calls += 1
            return {"统计": {"是否超支": self.calls == 1}}

    # 模型方案超支，回退方案通过同一校验。
    agent = GroceryMealAgent(seed=42)
    plans, _ = runner(agent, UserPrefs(days=1, budget=10), save_output=False, pantry_data={},
                      enable_llm_proposal=True, shopping_optimizer=Optimizer())
    assert plans and agent.last_proposal_status == "fallback"
    assert "local_fallback" in [step["node"] for step in agent.last_execution_trace]
