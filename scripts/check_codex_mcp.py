"""用本机 Codex CLI 和临时合成账号验证自然语言 MCP 规划。"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import database

ROOT = Path(__file__).resolve().parents[1]


def verified_plan_call(call):
    if (call.get("server"), call.get("tool"), call.get("status")) != ("meal_test", "plan_menu", "completed"):
        return False
    result = call.get("result")
    if not isinstance(result, dict):
        return False
    for content in result.get("content", []):
        try:
            data = json.loads(content.get("text", ""))
            days = data.get("days", [])
            if (isinstance(days, list) and len(days) == 7
                    and [d.get("day") for d in days] == list(range(1, 8))
                    and all(d.get(meal) for d in days for meal in ("breakfast", "lunch", "dinner"))):
                return True
        except (ValueError, AttributeError, TypeError):
            continue
    return False


def check(codex):
    original = database.DB_PATH
    try:
        with TemporaryDirectory(prefix="meal-codex-mcp-") as directory:
            database.DB_PATH = Path(directory) / "test.db"
            database.initialize_database()
            user = database.create_user("mcp-test@example.test", "synthetic-test-hash")
            token = database.issue_session(user["id"], days=1)
            env = os.environ.copy()
            env.update({"MEAL_AGENT_DB": str(database.DB_PATH), "MEAL_AGENT_MCP_SESSION_TOKEN": token})
            env.pop("MEAL_AGENT_MCP_CONFIRM_TOKEN", None)
            config = [
                f"mcp_servers.meal_test.command={json.dumps(sys.executable)}",
                f"mcp_servers.meal_test.args={json.dumps([str(ROOT / 'mcp_server.py')])}",
                'mcp_servers.meal_test.env_vars=["MEAL_AGENT_DB","MEAL_AGENT_MCP_SESSION_TOKEN"]',
                'mcp_servers.meal_test.enabled_tools=["plan_menu"]',
                'mcp_servers.meal_test.tools.plan_menu.approval_mode="approve"',
            ]
            command = [codex, "exec", "--ignore-user-config", "--ephemeral", "--sandbox", "read-only", "--json"]
            for item in config:
                command.extend(["-c", item])
            command.append("请使用 meal_test 的 plan_menu 工具为两个人规划七天三餐。不要修改库存。简要报告实际生成的天数。")
            result = subprocess.run(command, env=env, cwd=ROOT, capture_output=True, text=True,
                                    encoding="utf-8", timeout=180, check=False)
            events = []
            for line in result.stdout.splitlines():
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
            calls = [event.get("item", {}) for event in events if event.get("type") == "item.completed"
                     and event.get("item", {}).get("type") == "mcp_tool_call"]
            verified = any(verified_plan_call(call) for call in calls)
            if result.returncode or not verified:
                shapes = [{"keys": sorted(c), "server": c.get("server"), "tool": c.get("tool"),
                           "status": c.get("status"), "result_keys": sorted(c["result"]) if isinstance(c.get("result"), dict) else [],
                           "error_kind": _error_kind(c.get("error"))}
                          for c in calls]
                raise RuntimeError(f"Codex MCP 验证未通过：退出码 {result.returncode}，事件结构 {shapes}")
            return {"status": "passed", "client": "codex-cli", "plan_days": 7, "scope": "synthetic_account"}
    finally:
        database.DB_PATH = original


def _error_kind(error):
    text = str(error or "").lower()
    for kind, needles in {"permission": ("permission", "access denied"), "timeout": ("timeout", "timed out"),
                          "transport": ("transport", "connection", "closed"),
                          "approval": ("approval",), "schema": ("schema", "invalid argument", "validation")}.items():
        if any(needle in text for needle in needles):
            return kind
    return "other" if error else "none"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", default=shutil.which("codex") or "codex")
    args = parser.parse_args()
    print(json.dumps(check(args.codex), ensure_ascii=False))
