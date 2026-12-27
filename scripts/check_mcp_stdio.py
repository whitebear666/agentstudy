"""启动 MCP stdio 子进程并验证发现、公开查询及可选个人菜单规划。"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parents[1]


def _server_parameters(module: bool = False) -> StdioServerParameters:
    return StdioServerParameters(
        command=os.getenv("PYTHON") or sys.executable,
        args=["-m", "app.mcp_server"] if module else [str(ROOT / "mcp_server.py")],
        env=dict(os.environ),
        cwd=str(ROOT),
    )


def _json_result(result) -> dict:
    for item in result.content:
        content = getattr(item, "text", "")
        try:
            value = json.loads(content)
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            return value
    return {}


async def check(module: bool = False) -> dict:
    server = _server_parameters(module=module)
    async with stdio_client(server) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            required = {
                "search_recipes", "get_recipe", "plan_menu",
                "record_feedback", "update_pantry_item",
                "get_pantry", "get_expiring_items", "get_nutrition", "check_budget", "get_meal_history", "get_weather",
            }
            if not required.issubset(names):
                raise RuntimeError("MCP 工具发现不完整")
            metadata = {tool.name: (tool.meta or {}) for tool in tools.tools}
            expected_permissions = {
                "search_recipes": "read", "get_recipe": "read", "plan_menu": "read",
                "record_feedback": "write_low", "update_pantry_item": "write_confirm",
            }
            if any(metadata[name].get("permission") != permission for name, permission in expected_permissions.items()):
                raise RuntimeError("MCP 工具权限元数据不正确")
            search = await session.call_tool("search_recipes", {"keyword": "鸡蛋", "limit": 1})
            if search.isError:
                raise RuntimeError("MCP 公开菜谱查询失败")
            write_attempt = await session.call_tool("update_pantry_item", {
                "name": "冒烟测试食材", "quantity": 1, "unit": "个",
            })
            write_result = _json_result(write_attempt)
            if write_result.get("status") not in {"denied", "pending_confirmation"}:
                raise RuntimeError("MCP 缺少确认令牌时不应执行库存写入")
            result = {"protocol": "stdio", "discovered_tools": len(names), "recipe_query": "ok",
                      "permissions": "ok", "unconfirmed_write": write_result.get("status")}
            if os.getenv("MEAL_AGENT_MCP_SESSION_TOKEN"):
                plan = await session.call_tool("plan_menu", {"people": 2, "days": 7})
                if plan.isError or not plan.content:
                    raise RuntimeError("MCP 登录菜单规划失败")
                payload = _json_result(plan)
                days = payload.get("days", [])
                if (len(days) != 7 or [day.get("day") for day in days] != list(range(1, 8))
                        or any(not day.get(meal) for day in days for meal in ("breakfast", "lunch", "dinner"))):
                    raise RuntimeError("MCP 菜单规划响应格式无效")
                result["personal_plan"] = "ok"
            else:
                result["personal_plan"] = "skipped_no_session"
            return result


def main() -> None:
    async def both():
        return {"script": await check(), "module": await check(module=True)}

    print(json.dumps(asyncio.run(both()), ensure_ascii=False))


if __name__ == "__main__":
    main()
