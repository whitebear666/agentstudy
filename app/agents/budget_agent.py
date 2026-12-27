"""Budget-analysis agent for the shared shopping list.

Role:
    Estimate category costs and produce explainable cheaper-substitution options.

Related modules:
    menu_graph.py coordinates this agent with planning and nutrition analysis.
    skills/shopping_list_optimizer.py and skills/budget_enforcer.py provide
    deterministic price estimates and budget rules.
"""

from __future__ import annotations

from typing import Any, Dict


class BudgetAgent:
    def run(
        self, prefs: Any, shopping: Dict[str, str], optimizer: Any,
        enforcer: Any, quality_report: Dict[str, Any],
    ) -> Dict[str, Any]:
        if optimizer is None or enforcer is None:
            return {"quality_report": quality_report}
        try:
            optimized = optimizer.optimize(shopping, prefs.budget)
            stats = optimized.get("统计", {})
            report = dict(quality_report)
            report.update({
                "estimated_cost": stats.get("预估总价"),
                "budget_remaining_estimate": stats.get("剩余") if stats.get("估价完整", False) else None,
                "estimated_over_budget": stats.get("是否超支"),
                "estimated_cost_by_category": stats.get("分类小计", {}),
                "price_basis": "模拟参考价，非实时门店报价",
                "price_estimate_complete": stats.get("估价完整", False),
                "known_cost_subtotal": stats.get("已知小计", 0),
                "unknown_cost_items": stats.get("未知项目数", 0),
            })
            if prefs.budget is None:
                report["budget_status"] = "未设置预算；以下为模拟估价"
                suggestions = []
            elif stats.get("是否超支") is None:
                report["budget_status"] = "估价数据不足，无法判断是否在预算内"
                suggestions = []
            else:
                report["budget_status"] = (
                    f"模拟估价：预计超出预算至少 ¥{max(0, stats.get('已知小计', 0) - prefs.budget):.1f}"
                    if not stats.get("估价完整", False) and stats.get("是否超支") else
                    f"模拟估价：预计超出预算 ¥{abs(stats.get('剩余', 0)):.1f}"
                    if stats.get("是否超支") else
                    f"模拟估价：预算内，预计剩余 ¥{stats.get('剩余', 0):.1f}"
                )
                if stats.get("估价完整", False):
                    is_over, _, suggestions = enforcer.analyze_optimized_shopping(
                        optimized, prefs.budget, optimizer.estimate_cost
                    )
                    optimized["预算报告"] = enforcer.render_budget_report(
                        stats.get("预估总价", 0), prefs.budget, suggestions, is_over
                    )
                else:
                    suggestions = []
            report["budget_suggestions"] = [
                {
                    "original_item": item.original_item,
                    "original_price": item.original_price,
                    "suggested_item": item.suggested_item,
                    "suggested_price": item.suggested_price,
                    "savings": round(item.savings, 2),
                    "reason": item.reason,
                }
                for item in suggestions
            ]
            return {"quality_report": report, "optimized_shopping": optimized}
        except Exception as exc:
            report = dict(quality_report)
            report["price_estimate_error"] = str(exc)
            return {"quality_report": report}
