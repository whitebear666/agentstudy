import json

import pytest

from app.agents.tool_loop import RecipeToolLoop
from app.agent.tools import AgentToolRegistry
from command_schema import Command
from agent_controller import AgentController
from llm_qwen import QwenAPIError
from models import Meal


class FakeClient:
    def __init__(self, responses, usage=None):
        self.responses = list(responses)
        self.prompts = []
        self.last_usage = usage or {}

    def generate(self, prompt, system, temperature):
        self.prompts.append((prompt, system, temperature))
        return json.dumps(self.responses.pop(0), ensure_ascii=False)


def test_recipe_tool_loop_runs_allowlisted_tool_then_returns_final():
    client = FakeClient([
        {"type": "tool_call", "name": "search_recipes", "arguments": {"keyword": "豆腐", "limit": 2}},
        {"type": "final", "answer": "查到两道豆腐菜。"},
    ])
    loop = RecipeToolLoop(client)
    loop.tools["search_recipes"] = lambda _args: [{"name": "家常豆腐"}]
    assert loop.run("有什么豆腐菜") == "查到两道豆腐菜。"
    assert len(client.prompts) == 2
    assert "家常豆腐" in client.prompts[1][0]
    assert loop.last_steps[1]["tool_name"] == "search_recipes"
    assert loop.last_steps[1]["args_summary"] == {"keyword_chars": 2, "limit": 2}
    assert loop.last_steps[1]["result_summary"] == {"item_count": 1}
    assert "豆腐" not in json.dumps(loop.last_steps, ensure_ascii=False)


def test_recipe_tool_loop_executes_registry_recipe_tool():
    client = FakeClient([
        {"type": "tool_call", "name": "search_recipes", "arguments": {"keyword": "豆腐"}},
        {"type": "final", "answer": "可以做家常豆腐。"},
    ])
    loop = RecipeToolLoop(client, registry=AgentToolRegistry(None, recipes=[
        Meal("家常豆腐", {"豆腐": "300g"}, ["煎熟"]),
    ]))
    assert loop.run("有什么豆腐菜？") == "可以做家常豆腐。"
    transcript = json.loads(client.prompts[1][0])["tool_history"]
    assert json.loads(transcript[0]["result"])[0]["name"] == "家常豆腐"


def test_recipe_tool_loop_includes_bounded_prior_conversation():
    client = FakeClient([{"type": "final", "answer": "可以少放一点盐。"}])
    history = [{"role": "user", "content": "上一轮问了清淡做法"}]

    assert RecipeToolLoop(client).run("盐要放多少？", history=history) == "可以少放一点盐。"
    prompt = json.loads(client.prompts[0][0])
    assert prompt["conversation"] == history
    assert prompt["question"] == "盐要放多少？"


def test_recipe_tool_loop_rejects_unregistered_tool_and_bad_arguments():
    client = FakeClient([{"type": "tool_call", "name": "delete_account", "arguments": {}}])
    with pytest.raises(ValueError, match="未授权"):
        RecipeToolLoop(client).run("查菜")

    loop = RecipeToolLoop(FakeClient([]))
    with pytest.raises(ValueError, match="关键词无效"):
        loop._search({"keyword": "x" * 81})


def test_recipe_tool_loop_enforces_hard_step_limit():
    response = {"type": "tool_call", "name": "search_recipes", "arguments": {"keyword": "豆腐"}}
    client = FakeClient([response] * 4)
    loop = RecipeToolLoop(client, max_steps=1)
    loop.tools["search_recipes"] = lambda _args: []
    with pytest.raises(ValueError, match="次数限制"):
        loop.run("豆腐菜")
    assert len(client.prompts) == 2


def test_recipe_tool_loop_stops_before_next_call_when_token_budget_is_spent():
    call = {"type": "tool_call", "name": "search_recipes", "arguments": {"keyword": "豆腐"}}
    client = FakeClient([call, call], {"total_tokens": 500, "source": "provider"})
    loop = RecipeToolLoop(client, max_steps=3, max_total_tokens=512)
    loop.tools["search_recipes"] = lambda _args: []
    with pytest.raises(ValueError, match="token"):
        loop.run("豆腐")
    assert len(client.prompts) == 1
    assert loop.last_usage["source"] == "provider"
    assert loop.last_usage["total_tokens"] == 500
    assert loop.last_usage["budget_tokens"] == 512


def test_recipe_question_command_and_offline_controller_fallback(monkeypatch):
    assert Command.from_dict({"intent": "recipe_question"}).intent == "recipe_question"
    controller = AgentController()
    controller.agent.recipe_db = [Meal("番茄炒蛋", {"番茄": "2个", "鸡蛋": "3个"}, ["炒熟"])]

    def no_provider():
        raise QwenAPIError("no model configured")

    monkeypatch.setattr("agent_controller.get_qwen_client", no_provider)
    answer = controller.handle_user_message("番茄炒蛋怎么做？")
    assert "食材" in answer and "做法" in answer and "炒熟" in answer
    assert controller._recipe_chat_history[0] == {"role": "user", "content": "番茄炒蛋怎么做？"}
    controller.reset()
    assert controller._recipe_chat_history == []


def test_menu_generation_controller_records_request_usage(monkeypatch):
    controller = AgentController()
    monkeypatch.setattr(controller, "_generate", lambda **_kwargs: "菜单已生成")

    assert controller.generate() == "菜单已生成"
    assert controller.agent.last_model_usage == {
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "models": [],
        "providers": [],
        "source": "none",
        "budget_tokens": 12000,
        "budget_exceeded": False,
        "elapsed_seconds": controller.agent.last_model_usage["elapsed_seconds"],
        "time_budget_seconds": 120.0,
        "time_budget_exceeded": False,
    }
