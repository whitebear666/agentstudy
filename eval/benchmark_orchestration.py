"""离线比较两种菜单编排；不调用模型、不写用户数据。"""

import argparse
import json
import statistics
from time import perf_counter

from agent import GroceryMealAgent
from app.agents.menu_graph import run_menu_graph
from app.agents.menu_manual import run_manual_menu
from models import UserPrefs


def benchmark(repeats=10):
    if not 1 <= repeats <= 100:
        raise ValueError("重复次数必须为1到100")
    prefs = UserPrefs(people=2, days=1, avoid=["香菜"])
    timings = {"manual": [], "graph": []}
    equal = True
    for i in range(repeats):
        outputs = {}
        runners = [("manual", run_manual_menu), ("graph", run_menu_graph)]
        if i % 2:
            runners.reverse()
        for name, runner in runners:
            agent = GroceryMealAgent(seed=42)
            start = perf_counter()
            outputs[name] = runner(agent, prefs, save_output=False, enable_llm_proposal=False)
            timings[name].append((perf_counter() - start) * 1000)
        equal = equal and outputs["manual"] == outputs["graph"]
    return {"repeats": repeats, "outputs_equal": equal,
            "median_ms": {k: round(statistics.median(v), 2) for k, v in timings.items()},
            "scope": "单机单日离线，含菜单生成和分析，不含模型调用或持久化"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=10)
    print(json.dumps(benchmark(parser.parse_args().repeats), ensure_ascii=False, indent=2))
