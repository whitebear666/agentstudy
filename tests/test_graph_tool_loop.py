import json

import pytest

from app.agent.graph_loop import GraphAgentToolLoop
from app.agent.loop import AgentToolLoop
from app.agent.tools import AgentToolError, AgentToolRegistry


class Client:
    def __init__(self, messages):
        self.messages = iter(messages)
        self.prompts = []
        self.last_usage = {"total_tokens": 50, "source": "provider"}

    def generate(self, prompt, **kwargs):
        self.prompts.append(json.loads(prompt))
        return json.dumps(next(self.messages))


def test_graph_and_manual_tool_routes_match():
    messages = [{"type": "tool_call", "name": "get_weather", "arguments": {}},
                {"type": "tool_call", "name": "get_weather", "arguments": {}},
                {"type": "final", "answer": "完成"}]
    results = []
    for runner in (AgentToolLoop, GraphAgentToolLoop):
        client = Client(messages)
        result = runner(client, AgentToolRegistry(None, recipes=[]), allowed_tools=["get_weather"]).run("查询")
        results.append((result.answer, result.usage["total_tokens"],
                        [step["node"] for step in result.trace], client.prompts))
    assert results[0] == results[1]


@pytest.mark.parametrize("runner", [AgentToolLoop, GraphAgentToolLoop])
def test_graph_and_manual_reject_unauthorized_and_excess_steps(runner):
    call = {"type": "tool_call", "name": "get_weather", "arguments": {}}
    loop = runner(Client([call, call]), AgentToolRegistry(None, recipes=[]),
                  allowed_tools=["get_weather"], max_steps=1)
    with pytest.raises(AgentToolError, match="次数限制"):
        loop.run("查询")
    loop = runner(Client([call]), AgentToolRegistry(None, recipes=[]), allowed_tools=[])
    with pytest.raises(AgentToolError, match="未授权"):
        loop.run("查询")
