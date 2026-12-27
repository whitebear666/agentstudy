"""对比手写与 LangGraph 工具循环；不调用外部模型。"""

import argparse
import ast
import json
import statistics
from pathlib import Path
from time import perf_counter

from app.agent.graph_loop import GraphAgentToolLoop
from app.agent.loop import AgentToolLoop
from app.agent.tools import AgentToolRegistry


class FixtureClient:
    last_usage = {"total_tokens": 50, "source": "fixture"}

    def __init__(self):
        self.index = 0

    def generate(self, **kwargs):
        messages = [
            {"type": "tool_call", "name": "get_weather", "arguments": {}},
            {"type": "tool_call", "name": "get_weather", "arguments": {}},
            {"type": "final", "answer": "完成"},
        ]
        message = messages[self.index]
        self.index += 1
        return json.dumps(message, ensure_ascii=False)


def driver_lines():
    root = Path(__file__).resolve().parents[1] / "app/agent"

    def count(path, names):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        nodes = []
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in names:
                nodes.append(node)
            elif isinstance(node, ast.ClassDef):
                nodes.extend(item for item in node.body if isinstance(item, ast.FunctionDef) and item.name in names)
        return sum(node.end_lineno - node.lineno + 1 for node in nodes)

    return {"manual": count(root / "loop.py", {"_run"}),
            "graph": count(root / "graph_loop.py", {"_advance", "_finish", "_execute", "build_tool_graph", "_run"}),
            "shared_protocol_excluded": True}


def benchmark(repeats=10):
    if not 1 <= repeats <= 100:
        raise ValueError("重复次数必须为1到100")
    timings = {"manual": [], "graph": []}
    equal = True
    for i in range(repeats):
        outputs = {}
        runners = [("manual", AgentToolLoop), ("graph", GraphAgentToolLoop)]
        if i % 2:
            runners.reverse()
        for name, runner in runners:
            client = FixtureClient()
            loop = runner(client, AgentToolRegistry(None, recipes=[]), allowed_tools=["get_weather"])
            start = perf_counter()
            result = loop.run("查询天气")
            timings[name].append((perf_counter() - start) * 1000)
            outputs[name] = (result.answer, result.usage["total_tokens"], client.index,
                             [(s["node"], s.get("tool_name"), s["status"]) for s in result.trace])
        equal = equal and outputs["manual"] == outputs["graph"]
    return {"repeats": repeats, "outputs_equal": equal, "fixture_model_calls": client.index,
            "fixture_tokens": result.usage["total_tokens"], "driver_lines": driver_lines(),
            "median_ms": {k: round(statistics.median(v), 3) for k, v in timings.items()},
            "scope": "本地模拟模型及只读天气工具，不含网络或持久化"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=10)
    print(json.dumps(benchmark(parser.parse_args().repeats), ensure_ascii=False, indent=2))
