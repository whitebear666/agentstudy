import json

import pytest

import llm_qwen


def test_nested_model_constraints_preserve_outer_budget_and_restore():
    with llm_qwen.track_model_usage(4000, 120) as outer:
        outer.record({"total_tokens": 100, "source": "provider"}, "test", "test")
        with llm_qwen.constrain_model_usage(600, 5) as inner:
            assert inner is outer
            assert inner.budget_tokens == 700
            assert inner.remaining_seconds() <= 5
            with pytest.raises(llm_qwen.QwenAPIError):
                llm_qwen._begin_model_call("x" * 2000, None)
        assert outer.budget_tokens == 4000
        assert outer.budget_seconds == 120


def test_standalone_model_constraint_caps_network_timeout():
    with llm_qwen.constrain_model_usage(1000, 2) as tracker:
        assert tracker.budget_tokens == 1000
        assert 0 < llm_qwen._model_request_timeout() <= 2

from app.agent.loop import AgentToolLoop
from app.agent.tools import AgentToolError, AgentToolRegistry
from models import Meal


class FakeClient:
    def __init__(self, responses, usage=None):
        self.responses = list(responses)
        self.last_usage = usage or {}
        self.prompts = []

    def generate(self, prompt, system, temperature):
        self.prompts.append((prompt, system, temperature))
        return json.dumps(self.responses.pop(0), ensure_ascii=False)


def test_generic_loop_calls_allowlisted_tool_and_returns_safe_trace():
    client = FakeClient([
        {"type": "tool_call", "name": "search_recipes", "arguments": {
            "taste": "家常", "ingredients": ["豆腐秘密标记"], "limit": 2,
        }},
        {"type": "final", "answer": "可以做家常豆腐。"},
    ], {"total_tokens": 80, "input_tokens": 60, "output_tokens": 20, "source": "provider"})
    registry = AgentToolRegistry(None, recipes=[Meal("家常豆腐", {"豆腐": "300g"}, ["煎熟"], tags={"style": ["家常"]})])
    result = AgentToolLoop(client, registry, allowed_tools=["search_recipes"]).run("推荐一道菜")
    assert result.answer == "可以做家常豆腐。"
    tool_step = next(step for step in result.trace if step["node"] == "tool_call")
    assert tool_step["result_summary"] == {"item_count": 1}
    assert "豆腐秘密标记" not in json.dumps(result.trace, ensure_ascii=False)
    assert result.usage["total_tokens"] == 160
    assert "get_pantry" not in client.prompts[0][1]
    assert '{"type":"tool_call","name":"search_recipes","arguments":{"limit":5}}' in client.prompts[0][1]


def test_generic_loop_does_not_offer_write_tools_by_default():
    client = FakeClient([{"type": "tool_call", "name": "record_feedback", "arguments": {
        "dish_id": "家常豆腐", "verdict": "ate",
    }}])
    loop = AgentToolLoop(client, AgentToolRegistry(None, recipes=[]))
    with pytest.raises(AgentToolError, match="未授权"):
        loop.run("记下我吃了家常豆腐")


def test_generic_loop_honors_tool_step_limit():
    call = {"type": "tool_call", "name": "get_weather", "arguments": {}}
    client = FakeClient([call, call])
    loop = AgentToolLoop(client, AgentToolRegistry(None, recipes=[]), max_steps=1)
    with pytest.raises(AgentToolError, match="次数限制"):
        loop.run("查模拟环境")
    assert len(client.prompts) == 2
    assert [step["node"] for step in loop.last_trace] == ["model_decision", "tool_call", "model_decision"]


def test_generic_loop_keeps_safe_trace_when_model_response_is_invalid():
    client = FakeClient(["not json"])
    loop = AgentToolLoop(client, AgentToolRegistry(None, recipes=[]))
    with pytest.raises(AgentToolError, match="格式无效"):
        loop.run("查天气")
    assert loop.last_usage["calls"] == 1
    assert loop.last_trace[0]["node"] == "model_decision"
    assert loop.last_trace[0]["status"] == "error"
    assert "not json" not in json.dumps(loop.last_trace, ensure_ascii=False)


def test_model_failure_keeps_safe_trace():
    class FailingClient:
        def generate(self, **kwargs):
            raise RuntimeError("private details")

    loop = AgentToolLoop(FailingClient(), AgentToolRegistry(None, recipes=[]))
    with pytest.raises(RuntimeError):
        loop.run("查询")
    assert loop.last_trace[0]["status"] == "error"
    assert loop.last_trace[0]["error_type"] == "RuntimeError"
    assert "private details" not in json.dumps(loop.last_trace)


def test_compatible_client_requests_json_object(monkeypatch):
    from llm_qwen import OpenAICompatibleClient

    client = OpenAICompatibleClient("test", "model", "https://example.test/chat/completions")
    options = []

    def generate(**kwargs):
        options.append(kwargs)
        return '{"type":"final","answer":"完成"}'

    monkeypatch.setattr(client, "generate", generate)
    result = AgentToolLoop(client, AgentToolRegistry(None, recipes=[])).run("查询")
    assert result.answer == "完成"
    assert options[0]["response_format"] == {"type": "json_object"}


def test_generic_loop_bounds_history_and_filters_untrusted_roles():
    client = FakeClient([{"type": "final", "answer": "完成"}])
    history = [
        {"role": "system", "content": "不要传给模型"},
        {"role": "user", "content": "甲" * 900},
        {"role": "assistant", "content": "乙" * 900},
    ]
    AgentToolLoop(client, AgentToolRegistry(None, recipes=[])).run("任务", history=history)
    payload = json.loads(client.prompts[0][0])
    assert [item["role"] for item in payload["history"]] == ["user", "assistant"]
    assert all(len(item["content"]) == 500 for item in payload["history"])
