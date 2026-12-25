"""离线比较两种菜单编排；不调用模型、不写用户数据。"""

import argparse
import ast
import json
import statistics
from pathlib import Path
from time import perf_counter

from agent import GroceryMealAgent
from app.agents.menu_graph import run_menu_graph
from app.agents.menu_manual import run_manual_menu
from models import UserPrefs
from skills.budget_enforcer import BudgetEnforcerSkill
from skills.price_fetcher import PriceFetcher
from skills.shopping_list_optimizer import ShoppingListOptimizer


def orchestration_lines():
    """统计编排函数的物理行数，业务节点另计，不代表复杂度。"""
    root = Path(__file__).resolve().parents[1] / "app/agents"
    def count(file, names):
        tree = ast.parse((root / file).read_text(encoding="utf-8"))
        return sum(node.end_lineno - node.lineno + 1 for node in tree.body
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names)
    return {"manual": count("menu_manual.py", {"run_manual_menu"}),
            "graph": count("menu_graph.py", {"build_menu_graph", "run_menu_graph", "_traced_node"}),
            "shared_nodes_excluded": True}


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
            optimizer = ShoppingListOptimizer(PriceFetcher(use_cache=False, persist_cache=False))
            enforcer = BudgetEnforcerSkill()
            start = perf_counter()
            outputs[name] = runner(agent, prefs, save_output=False, enable_llm_proposal=False,
                                   shopping_optimizer=optimizer, budget_enforcer=enforcer)
            timings[name].append((perf_counter() - start) * 1000)
        equal = equal and outputs["manual"] == outputs["graph"]
    return {"repeats": repeats, "outputs_equal": equal, "orchestration_lines": orchestration_lines(),
            "median_ms": {k: round(statistics.median(v), 2) for k, v in timings.items()},
            "scope": "单机单日离线，含菜单生成和分析，不含模型调用或持久化"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=10)
    print(json.dumps(benchmark(parser.parse_args().repeats), ensure_ascii=False, indent=2))
