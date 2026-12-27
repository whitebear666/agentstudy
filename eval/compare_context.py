"""成对比较天气上下文对实际菜单的影响；不调用模型或写用户数据。"""

import argparse
import json
from datetime import date

from agent import GroceryMealAgent
from eval.run_eval import dishes, MEALS
from models import UserPrefs


def measure(seed=42):
    contexts = {"normal": None, "cold": {"temperature_c": 2}, "hot": {"temperature_c": 34}}
    results = {}
    for name, context in contexts.items():
        agent = GroceryMealAgent(seed=seed, planning_start=date(2026, 12, 21))
        plans, _ = agent.plan(UserPrefs(people=2, days=3, today_status=context), pantry_data={})
        meals = [m for day in plans for kind in MEALS for m in dishes(getattr(day, kind))]
        results[name] = {
            "dish_count": len(meals),
            "warm_count": sum(any(w in m.name for w in ("汤", "粥", "炖", "煲")) for m in meals),
            "light_count": sum(any(w in m.name for w in ("凉拌", "沙拉", "蒸", "白灼")) for m in meals),
            "names": [m.name for m in meals],
        }
    normal = set(results["normal"]["names"])
    for name in ("cold", "hot"):
        results[name]["changed_names"] = len(set(results[name]["names"]) - normal)
    return {"seed": seed, "planning_start": "2026-12-21", "contexts": results,
            "note": "计数为菜名关键词代理指标，不证明营养或口味；其他排序约束可能抵消天气偏好。"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    print(json.dumps(measure(parser.parse_args().seed), ensure_ascii=False, indent=2))
