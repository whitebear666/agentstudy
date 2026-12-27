import json

from scripts.check_codex_mcp import verified_plan_call


def test_codex_plan_event_requires_complete_authenticated_tool_result():
    days = [{"day": i, "breakfast": {"main": "蛋"}, "lunch": {"main": "饭"},
             "dinner": {"main": "菜"}} for i in range(1, 8)]
    call = {"server": "meal_test", "tool": "plan_menu", "status": "completed",
            "result": {"content": [{"text": json.dumps({"days": days})}]}}
    assert verified_plan_call(call)
    assert not verified_plan_call({**call, "status": "failed"})
    assert not verified_plan_call({**call, "server": "other"})
    days[-1].pop("dinner")
    call["result"]["content"][0]["text"] = json.dumps({"days": days})
    assert not verified_plan_call(call)
    call["result"]["content"][0]["text"] = '{"error":"unauthorized"}'
    assert not verified_plan_call(call)
