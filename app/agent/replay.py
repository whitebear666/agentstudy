"""播放安全执行轨迹；不重新执行模型、工具或菜单生成。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import database

PUBLIC_REPLAY_TOOLS = {"search_recipes", "get_recipe", "get_nutrition", "check_budget", "get_weather"}


def verify_tool_summaries(trace, inputs, registry):
    """用操作者提供的参数核对公开只读工具摘要，不恢复原始模型运行。"""
    from app.agent.loop import AgentToolLoop

    calls = [step for step in trace if step.get("node") == "tool_call"]
    if not isinstance(inputs, list) or len(inputs) != len(calls):
        raise ValueError("参数条数必须与工具调用次数一致")
    for step, supplied in zip(calls, inputs):
        if (not isinstance(supplied, dict) or supplied.get("name") != step.get("tool_name")
                or supplied.get("name") not in PUBLIC_REPLAY_TOOLS or step.get("status") != "ok"
                or not isinstance(supplied.get("arguments"), dict)):
            raise ValueError("仅允许按原顺序验证成功的公开只读工具")
    results = []
    for step, supplied in zip(calls, inputs):
        name, arguments = supplied["name"], supplied["arguments"]
        result = registry.call(name, arguments)
        summary = AgentToolLoop._safe_summary(name, arguments, result)["result_summary"]
        expected = step.get("result_summary")
        status = "unverified" if not isinstance(expected, dict) or not expected else (
            "match" if all(summary.get(key) == value for key, value in expected.items()) else "mismatch")
        results.append({"tool": name, "status": status})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="播放已保存的安全 Agent 执行轨迹")
    parser.add_argument("run_id", type=int, help="Agent 运行编号")
    parser.add_argument("--verify-inputs", type=Path, help="显式提供公开只读工具参数 JSON 文件")
    args = parser.parse_args()
    run = database.get_agent_run(args.run_id)
    if run is None:
        parser.error("找不到该运行记录")
    print(f"运行 #{run['id']} · {run['run_type']} · {run['created_at']}")
    print("安全轨迹播放（不会重新执行）")
    for index, step in enumerate(run["trace"], start=1):
        line = f"{index:02d}. {step['node']} · {step['status']} · {step['duration_ms']:.2f} ms"
        if step.get("error_type"):
            line += f" · {step['error_type']}"
        if step.get("tool_name"):
            line += f" · 工具={step['tool_name']}"
        for key in ("args_summary", "result_summary"):
            if step.get(key):
                line += f" · {key}={step[key]}"
        if step.get("total_tokens") is not None:
            line += f" · token={step['total_tokens']} (输入{step.get('input_tokens', 0)}/输出{step.get('output_tokens', 0)})"
        print(line)
    if args.verify_inputs:
        from agent import GroceryMealAgent
        from app.agent.tools import AgentToolRegistry

        try:
            inputs = json.loads(args.verify_inputs.read_text(encoding="utf-8-sig"))
            recipes = [meal for meal in GroceryMealAgent().recipe_db if meal.tags.get("source") != "custom"]
            results = verify_tool_summaries(run["trace"], inputs, AgentToolRegistry(None, recipes=recipes))
        except (OSError, ValueError) as exc:
            parser.error(f"只读验证失败：{type(exc).__name__}")
        print(json.dumps(results, ensure_ascii=False))
        if not results or any(item["status"] != "match" for item in results):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
