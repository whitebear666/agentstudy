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

from langgraph.graph import END, START, StateGraph
from app.agents.budget_agent import BudgetAgent
from app.agents.nutrition_agent import NutritionAgent
from app.agents.quality_agent import MenuQualityAgent


class MenuPlanState(TypedDict, total=False):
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


def _validate_request(state: MenuPlanState) -> Dict[str, Any]:
    prefs = state["prefs"]
    people = int(prefs.people)
    days = int(prefs.days)
    if not 1 <= people <= 10:
        raise ValueError("用餐人数必须为1到10人")
    if not 1 <= days <= 14:
        raise ValueError("规划天数必须为1到14天")
    return {}


def _generate_plan(state: MenuPlanState) -> Dict[str, Any]:
    plans, shopping = state["agent"].plan(
        state["prefs"], pantry_data=state.get("pantry_data")
    )
    return {"plans": plans, "shopping": shopping}


def _validate_plan(state: MenuPlanState) -> Dict[str, Any]:
    """Reject incomplete planner output before it can overwrite saved artifacts."""
    report = MenuQualityAgent().run(
        state["prefs"], state.get("plans", []), state.get("shopping", {})
    )
    return {"quality_report": report}


def _analyze_nutrition(state: MenuPlanState) -> Dict[str, Any]:
    """专责营养估算与健康目标评估。"""
    return {"quality_report": NutritionAgent().run(
        state["prefs"], state["plans"], state.get("quality_report", {})
    )}


def _analyze_budget(state: MenuPlanState) -> Dict[str, Any]:
    """专责估算购物成本和生成可解释的替换建议。"""
    return BudgetAgent().run(
        state["prefs"], state["shopping"], state.get("shopping_optimizer"),
        state.get("budget_enforcer"), state.get("quality_report", {}),
    )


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
    graph.add_node("validate_request", _validate_request)
    graph.add_node("generate_plan", _generate_plan)
    graph.add_node("quality_check", _validate_plan)
    graph.add_node("nutrition_analysis", _analyze_nutrition)
    graph.add_node("budget_analysis", _analyze_budget)
    graph.add_node("persist_plan", _persist_plan)
    graph.add_edge(START, "validate_request")
    graph.add_edge("validate_request", "generate_plan")
    graph.add_edge("generate_plan", "quality_check")
    graph.add_edge("quality_check", "nutrition_analysis")
    graph.add_edge("nutrition_analysis", "budget_analysis")
    graph.add_edge("budget_analysis", "persist_plan")
    graph.add_edge("persist_plan", END)
    return graph.compile()


_menu_graph = build_menu_graph()


def run_menu_graph(
    agent, prefs, save_output: bool = True, pantry_data=None,
    shopping_optimizer=None, budget_enforcer=None,
):
    result = _menu_graph.invoke(
        {
            "agent": agent,
            "prefs": prefs,
            "pantry_data": pantry_data,
            "save_output": save_output,
            "shopping_optimizer": shopping_optimizer,
            "budget_enforcer": budget_enforcer,
        }
    )
    return result["plans"], result["shopping"]
