"""手动菜单编排，与 LangGraph 共用业务节点，供同条件评测。"""

from app.agents.menu_graph import (
    _analyze_budget, _analyze_nutrition, _generate_plan, _persist_plan,
    _local_fallback, _prepare_retry, _propose_menu, _quality_route, _reject_invalid_plan,
    _traced_node, _validate_plan, _validate_request,
)


def run_manual_menu(agent, prefs, *, pantry_data=None, enable_llm_proposal=False,
                    save_output=False, shopping_optimizer=None, budget_enforcer=None):
    state = {
        "tool_loop_mode": "manual",
        "agent": agent, "prefs": prefs, "pantry_data": pantry_data,
        "enable_llm_proposal": enable_llm_proposal, "save_output": save_output,
        "shopping_optimizer": shopping_optimizer, "budget_enforcer": budget_enforcer,
        "generation_attempt": 0, "execution_trace": [],
    }

    def step(name, node):
        state.update(_traced_node(name, node)(state))

    step("validate_request", _validate_request)
    step("llm_proposal", _propose_menu)
    while True:
        step("generate_plan", _generate_plan)
        step("quality_check", _validate_plan)
        route = _quality_route(state)
        if route == "continue":
            break
        if route == "fallback":
            step("local_fallback", _local_fallback)
            continue
        if route == "reject":
            step("reject_invalid_plan", _reject_invalid_plan)
        step("prepare_retry", _prepare_retry)
        if enable_llm_proposal and not state.get("local_fallback"):
            step("llm_proposal", _propose_menu)
    step("nutrition_analysis", _analyze_nutrition)
    step("budget_analysis", _analyze_budget)
    step("persist_plan", _persist_plan)
    agent.last_execution_trace = state["execution_trace"]
    agent.last_proposal_status = state.get("proposal_status", "disabled")
    agent.last_proposal_overlap = state.get("quality_report", {}).get("proposal_overlap")
    return state["plans"], state["shopping"]
