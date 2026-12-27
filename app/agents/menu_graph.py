"""LangGraph orchestration for structured meal-plan generation.

Role:
    Validate a planning request, invoke the existing domain planner, then persist
    its artifacts as explicit, traceable graph nodes.

Related modules:
    agent.py owns recipe filtering, meal composition, and artifact formatting.
    agent_controller.py calls GroceryMealAgent.run() through this graph.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict
from time import perf_counter

from langgraph.graph import END, START, StateGraph
from app.agents.budget_agent import BudgetAgent
from app.agents.nutrition_agent import NutritionAgent
from app.agents.quality_agent import MenuQualityAgent

MAX_PLAN_RETRIES = 2

class MenuPlanState(TypedDict, total=False):
    tool_loop_mode: str
    agent: Any
    prefs: Any
    pantry_data: Optional[Dict[str, Any]]
    save_output: bool
    shopping_optimizer: Any
    budget_enforcer: Any
    plans: List[Any]
    shopping: Dict[str, str]
    optimized_shopping: Dict[str, Any]
    quality_report: Dict[str, Any]
    execution_trace: List[Dict[str, Any]]
    generation_attempt: int
    quality_error: Optional[str]
    retry_available: bool
    candidate_rankings: Optional[Dict[str, List[str]]]
    proposal_status: str
    enable_llm_proposal: bool
    local_fallback: bool
    max_retries: int
    generation_error: Optional[str]


def _validate_request(state: MenuPlanState) -> Dict[str, Any]:
    from llm_qwen import get_config_value

    prefs = state["prefs"]
    people = int(prefs.people)
    days = int(prefs.days)
    if not 1 <= people <= 10:
        raise ValueError("用餐人数必须为1到10人")
    if not 1 <= days <= 14:
        raise ValueError("规划天数必须为1到14天")
    try:
        retries = int(get_config_value("MEAL_AGENT_PLAN_RETRIES", str(MAX_PLAN_RETRIES)))
    except ValueError:
        raise ValueError("菜单重试次数必须为0到2") from None
    if not 0 <= retries <= MAX_PLAN_RETRIES:
        raise ValueError("菜单重试次数必须为0到2")
    return {"max_retries": retries}


def _propose_menu(state: MenuPlanState) -> Dict[str, Any]:
    if not state.get("enable_llm_proposal", False):
        return {"candidate_rankings": None, "proposal_status": "disabled"}
    try:
        from llm_qwen import get_qwen_client
        from app.agents.menu_proposal import propose_recipe_rankings

        options = {}
        if state.get("tool_loop_mode") == "manual":
            from app.agent.loop import AgentToolLoop

            options["loop_class"] = AgentToolLoop
        rankings, detail_trace = propose_recipe_rankings(
            state["agent"], state["prefs"], get_qwen_client(),
            validation_feedback=state.get("quality_error"),
            **options,
        )
        return {"candidate_rankings": rankings, "proposal_status": "applied",
                "detail_trace": detail_trace}
    except Exception as exc:
        from app.agents.menu_proposal import MenuProposalError

        detail_trace = exc.trace if isinstance(exc, MenuProposalError) else []
        detail_trace = [*detail_trace, {
            "node": "proposal_fallback", "status": "error", "duration_ms": 0,
            "error_type": exc.error_type if isinstance(exc, MenuProposalError) else type(exc).__name__,
        }]
        return {"candidate_rankings": None, "proposal_status": "fallback",
                "detail_trace": detail_trace}


def _generate_plan(state: MenuPlanState) -> Dict[str, Any]:
    try:
        plans, shopping = state["agent"].plan(
            state["prefs"], pantry_data=state.get("pantry_data"),
            retry_index=state.get("generation_attempt", 0),
            candidate_rankings=state.get("candidate_rankings"),
        )
    except ValueError:
        if state.get("proposal_status") != "applied" or state.get("local_fallback"):
            raise
        return {"plans": [], "shopping": {}, "generation_error": "模型候选无法组合成菜单"}
    return {"plans": plans, "shopping": shopping, "generation_error": None}


def _validate_plan(state: MenuPlanState) -> Dict[str, Any]:
    """Reject incomplete planner output before it can overwrite saved artifacts."""
    try:
        if state.get("generation_error"):
            raise ValueError(state["generation_error"])
        report = MenuQualityAgent().run(
            state["prefs"], state.get("plans", []), state.get("shopping", {})
        )
        optimizer = state.get("shopping_optimizer")
        budget = state["prefs"].budget
        if (state.get("proposal_status") == "applied" and optimizer is not None
                and budget is not None):
            stats = optimizer.optimize(state.get("shopping", {}), budget).get("统计", {})
            if stats.get("是否超支") is True:
                raise ValueError("预算校验未通过：已知参考费用超过预算")
        report["retry_count"] = state.get("generation_attempt", 0)
        report["local_fallback"] = state.get("local_fallback", False)
        rankings = state.get("candidate_rankings") or {}
        if rankings:
            proposed_slots = matched_slots = 0
            for day in state.get("plans", []):
                for kind in ("breakfast", "lunch", "dinner"):
                    names = rankings.get(f"{day.day_index}:{kind}") or rankings.get(kind, [])
                    if not names:
                        continue
                    proposed_slots += 1
                    mealset = getattr(day, kind)
                    selected = [meal for meal in (mealset.main, mealset.side, mealset.staple,
                                                   mealset.soup, *mealset.extras) if meal]
                    matched_slots += any(meal.name in names for meal in selected)
            report["proposal_overlap"] = {"proposed_meal_slots": proposed_slots,
                                          "matched_meal_slots": matched_slots,
                                          "note": "仅表示候选与最终菜单有交集，不证明模型改变了选择"}
        return {"quality_report": report, "quality_error": None, "retry_available": False}
    except ValueError as exc:
        attempt = state.get("generation_attempt", 0)
        can_retry = attempt < state.get("max_retries", MAX_PLAN_RETRIES)
        return {
            "quality_report": {"valid": False},
            "quality_error": str(exc),
            "retry_available": can_retry,
            "generation_attempt": attempt + 1 if can_retry else attempt,
        }


def _prepare_retry(state: MenuPlanState) -> Dict[str, Any]:
    return {"retry_available": False}


def _reject_invalid_plan(state: MenuPlanState) -> Dict[str, Any]:
    raise ValueError(state.get("quality_error") or "菜单未通过结构校验")


def _quality_route(state: MenuPlanState) -> str:
    if not state.get("quality_error"):
        return "continue"
    if state.get("retry_available"):
        return "retry"
    if state.get("proposal_status") == "applied" and not state.get("local_fallback"):
        return "fallback"
    return "reject"


def _local_fallback(state: MenuPlanState) -> Dict[str, Any]:
    return {"candidate_rankings": None, "proposal_status": "fallback", "local_fallback": True,
            "generation_attempt": 0, "quality_error": None, "retry_available": False}


def _analyze_nutrition(state: MenuPlanState) -> Dict[str, Any]:
    """专责营养估算与健康目标评估。"""
    return {"quality_report": NutritionAgent().run(
        state["prefs"], state["plans"], state.get("quality_report", {})
    )}


def _analyze_budget(state: MenuPlanState) -> Dict[str, Any]:
    """专责估算购物成本和生成可解释的替换建议。"""
    result = BudgetAgent().run(
        state["prefs"], state["shopping"], state.get("shopping_optimizer"),
        state.get("budget_enforcer"), state.get("quality_report", {}),
    )
    report = dict(result.get("quality_report", state.get("quality_report", {})))
    report["proposal_mode"] = {
        "applied": "AI辅助候选排序；菜单由本地规则组合并校验",
        "fallback": "AI建议不可用，已回退本地规则",
        "disabled": "本地规则推荐",
    }.get(state.get("proposal_status"), "本地规则推荐")
    return {**result, "quality_report": report}


def analyze_menu_artifacts(
    prefs, plans, shopping, shopping_optimizer, budget_enforcer
) -> Dict[str, Any]:
    """Run the graph's nutrition and budget analysis for generated or edited menus."""
    state: MenuPlanState = {
        "prefs": prefs,
        "plans": plans,
        "shopping": shopping,
        "shopping_optimizer": shopping_optimizer,
        "budget_enforcer": budget_enforcer,
        "quality_report": {
            "valid": True,
            "planned_days": len(plans),
            "shopping_item_count": len(shopping),
            "budget": prefs.budget,
            "budget_status": "未核价，不能保证不超预算" if prefs.budget is not None else "未设置预算",
        },
    }
    state.update(_analyze_nutrition(state))
    state.update(_analyze_budget(state))
    return {
        "quality_report": state.get("quality_report", {}),
        "optimized_shopping": state.get("optimized_shopping"),
    }


def _persist_plan(state: MenuPlanState) -> Dict[str, Any]:
    if state.get("save_output", True):
        state["agent"]._persist_output(state["prefs"], state["plans"], state["shopping"])
        optimized = state.get("optimized_shopping")
        if optimized is not None:
            agent = state["agent"]
            agent.write_json.run(f"{agent.output_dir}/shopping_list_optimized.json", optimized)
            agent.write_text.run(
                f"{agent.output_dir}/shopping_list.md",
                state["shopping_optimizer"].to_markdown(optimized),
            )
        state["agent"].write_json.run(
            f"{state['agent'].output_dir}/quality_report.json", state["quality_report"]
        )
    return {}


def build_menu_graph():
    graph = StateGraph(MenuPlanState)
    nodes = {
        "validate_request": _validate_request,
        "llm_proposal": _propose_menu,
        "generate_plan": _generate_plan,
        "quality_check": _validate_plan,
        "prepare_retry": _prepare_retry,
        "local_fallback": _local_fallback,
        "reject_invalid_plan": _reject_invalid_plan,
        "nutrition_analysis": _analyze_nutrition,
        "budget_analysis": _analyze_budget,
        "persist_plan": _persist_plan,
    }
    for name, node in nodes.items():
        graph.add_node(name, _traced_node(name, node))
    graph.add_edge(START, "validate_request")
    graph.add_edge("validate_request", "llm_proposal")
    graph.add_edge("llm_proposal", "generate_plan")
    graph.add_edge("generate_plan", "quality_check")
    graph.add_conditional_edges(
        "quality_check",
        _quality_route,
        {"continue": "nutrition_analysis", "retry": "prepare_retry", "reject": "reject_invalid_plan", "fallback": "local_fallback"},
    )
    graph.add_conditional_edges(
        "prepare_retry", lambda state: "propose" if state.get("enable_llm_proposal") and not state.get("local_fallback") else "local",
        {"propose": "llm_proposal", "local": "generate_plan"},
    )
    graph.add_edge("reject_invalid_plan", END)
    graph.add_edge("local_fallback", "generate_plan")
    graph.add_edge("nutrition_analysis", "budget_analysis")
    graph.add_edge("budget_analysis", "persist_plan")
    graph.add_edge("persist_plan", END)
    return graph.compile().with_config({"recursion_limit": 80})


def _traced_node(name, node):
    def run(state: MenuPlanState) -> Dict[str, Any]:
        started = perf_counter()
        trace = list(state.get("execution_trace", []))
        try:
            result = node(state)
        except Exception as exc:
            trace.append({
                "node": name,
                "duration_ms": round((perf_counter() - started) * 1000, 2),
                "status": "error",
                "error_type": type(exc).__name__,
            })
            agent = state.get("agent")
            if agent is not None:
                agent.last_execution_trace = trace
            raise
        trace.append({"node": name, "duration_ms": round((perf_counter() - started) * 1000, 2), "status": "ok"})
        trace.extend(result.get("detail_trace", []))
        return {**result, "execution_trace": trace}

    return run


_menu_graph = build_menu_graph()


def run_menu_graph(
    agent, prefs, save_output: bool = True, pantry_data=None,
    shopping_optimizer=None, budget_enforcer=None, enable_llm_proposal: Optional[bool] = None,
):
    if enable_llm_proposal is None:
        from llm_qwen import get_config_value

        enable_llm_proposal = get_config_value("MEAL_AGENT_LLM_MENU_PROPOSAL", "0").strip().casefold() in {"1", "true", "yes", "on"}
    result = _menu_graph.invoke(
        {
            "agent": agent,
            "prefs": prefs,
            "generation_attempt": 0,
            "enable_llm_proposal": enable_llm_proposal,
            "pantry_data": pantry_data,
            "save_output": save_output,
            "shopping_optimizer": shopping_optimizer,
            "budget_enforcer": budget_enforcer,
        }
    )
    agent.last_execution_trace = result.get("execution_trace", [])
    agent.last_proposal_status = result.get("proposal_status", "disabled")
    agent.last_proposal_overlap = result.get("quality_report", {}).get("proposal_overlap")
    return result["plans"], result["shopping"]


def replay_menu_graph(agent, prefs, retry_index: int = 0, pantry_data=None):
    """Re-run one deterministic candidate window without writing user artifacts.

    The caller supplies the original preferences and pantry data; the graph does
    not persist a replay snapshot containing potentially sensitive information.
    """
    if not 0 <= int(retry_index) <= MAX_PLAN_RETRIES:
        raise ValueError(f"重放候选窗口必须为0到{MAX_PLAN_RETRIES}")
    return _menu_graph.invoke({
        "agent": agent,
        "prefs": prefs,
        "pantry_data": pantry_data,
        "save_output": False,
        "generation_attempt": int(retry_index),
        "enable_llm_proposal": False,
    })
