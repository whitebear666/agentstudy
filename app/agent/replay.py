"""播放安全执行轨迹；不重新执行模型、工具或菜单生成。"""

from __future__ import annotations

import argparse

import database


def main() -> None:
    parser = argparse.ArgumentParser(description="播放已保存的安全 Agent 执行轨迹")
    parser.add_argument("run_id", type=int, help="Agent 运行编号")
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


if __name__ == "__main__":
    main()
