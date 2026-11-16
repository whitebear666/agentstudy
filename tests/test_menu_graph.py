from __future__ import annotations

import pytest

from app.agents.menu_graph import analyze_menu_artifacts, build_menu_graph
from models import DayPlan, Meal, MealSet, RecipeMeta, UserPrefs
from skills.budget_enforcer import BudgetEnforcerSkill
from skills.shopping_list_optimizer import ShoppingListOptimizer


def _plan(day_index=1):
    meal = Meal("西红柿炒蛋", {"西红柿": "2个"}, ["切块", "炒熟"], RecipeMeta(2, 20, 4.5))
    mealset = MealSet(main=meal)
    return DayPlan(day_index=day_index, breakfast=mealset, lunch=mealset, dinner=mealset)


class FakeAgent:
    def __init__(self, plans, shopping):
        self.plans = plans
        self.shopping = shopping
        self.persisted = False
        self.output_dir = "unused"
        self.write_json = self

    def run(self, _path, report):
        self.report = report

    def plan(self, prefs, pantry_data=None):
        return self.plans, self.shopping

    def _persist_output(self, prefs, plans, shopping):
        self.persisted = True


def test_graph_validates_plan_before_persisting():
    agent = FakeAgent([_plan()], {"西红柿": "2个"})
    result = build_menu_graph().invoke({"agent": agent, "prefs": UserPrefs(days=1, budget=80)})
    assert agent.persisted
    report = result["quality_report"]
    assert report["valid"] is True
    assert report["planned_days"] == 1
    assert report["shopping_item_count"] == 1
    assert report["budget_status"] == "未核价，不能保证不超预算"
    assert report["nutrition_by_day"][0]["day"] == 1
    assert "total" in report["nutrition_by_day"][0]
    assert "医疗建议" in report["nutrition_notice"]


def test_graph_assesses_supported_health_goal():
    agent = FakeAgent([_plan()], {})
    result = build_menu_graph().invoke({
        "agent": agent,
        "prefs": UserPrefs(days=1, health_goal="减脂"),
        "save_output": False,
    })
    report = result["quality_report"]
    assert report["health_goal"] == "减脂"
    assert report["health_goal_assessments"][0]["goal"] == "减脂"
    assert isinstance(report["health_goal_assessments"][0]["suggestions"], list)


def test_graph_budget_node_estimates_and_reports_over_budget(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = build_menu_graph().invoke({
        "agent": FakeAgent([_plan()], {"西红柿": "2个"}),
        "prefs": UserPrefs(days=1, budget=1),
        "shopping_optimizer": ShoppingListOptimizer(),
        "budget_enforcer": BudgetEnforcerSkill(),
        "save_output": False,
    })

    report = result["quality_report"]
    assert result["optimized_shopping"]["蔬菜"][0]["name"] == "西红柿"
    assert report["estimated_cost"] == 3.0
    assert report["estimated_over_budget"] is True
    assert report["budget_status"].startswith("模拟估价：预计超出预算")
def test_graph_marks_health_assessment_incomplete_for_unknown_ingredients():
    unknown_meal = Meal("自制菜", {"家传香料粉": "1勺"}, ["混合"], RecipeMeta(1, 5, 4.0))
    mealset = MealSet(main=unknown_meal)
    plan = DayPlan(day_index=1, breakfast=mealset, lunch=mealset, dinner=mealset)
    result = build_menu_graph().invoke({
        "agent": FakeAgent([plan], {}),
        "prefs": UserPrefs(days=1, health_goal="减脂"),
        "save_output": False,
    })
    report = result["quality_report"]
    assert report["nutrition_by_day"][0]["unknown_ingredients"] == ["家传香料粉"]
    assessment = report["health_goal_assessments"][0]
    assert assessment["status"] == "insufficient_data"
    assert assessment["unknown_ingredients"] == ["家传香料粉"]
    assert "可能偏低" in report["nutrition_notice"]


def test_shared_menu_analysis_preserves_unknown_ingredient_warning():
    unknown_meal = Meal("自制菜", {"家传香料粉": "1勺"}, ["混合"], RecipeMeta(1, 5, 4.0))
    mealset = MealSet(main=unknown_meal)
    plan = DayPlan(day_index=1, breakfast=mealset, lunch=mealset, dinner=mealset)

    result = analyze_menu_artifacts(
        UserPrefs(days=1, health_goal="减脂"),
        [plan],
        {},
        ShoppingListOptimizer(),
        BudgetEnforcerSkill(),
    )

    report = result["quality_report"]
    assert report["health_goal_assessments"][0]["status"] == "insufficient_data"
    assert report["health_goal_assessments"][0]["unknown_ingredients"] == ["家传香料粉"]
    assert "部分食材缺少本地营养数据" in report["nutrition_notice"]


def test_graph_rejects_empty_meal_before_persisting():
    plan = _plan()
    plan.lunch = MealSet(main=None)
    agent = FakeAgent([plan], {})

    with pytest.raises(ValueError, match="第1天午餐没有可用菜品"):
        build_menu_graph().invoke({"agent": agent, "prefs": UserPrefs(days=1)})

    assert not agent.persisted


@pytest.mark.parametrize(
    "plans,shopping,message",
    [
        ([], {}, "菜单天数校验失败"),
        ([_plan(), _plan()], {}, "菜单包含重复的日期序号"),
        ([_plan(1), _plan(3)], {}, "菜单日期序号必须从第1天连续排列"),
    ],
)
def test_graph_rejects_invalid_plan_without_persisting(plans, shopping, message):
    agent = FakeAgent(plans, shopping)
    days = 2 if len(plans) == 2 else 1
    with pytest.raises(ValueError, match=message):
        build_menu_graph().invoke({"agent": agent, "prefs": UserPrefs(days=days)})
    assert not agent.persisted


@pytest.mark.parametrize(
    "prefs,message",
    [
        (UserPrefs(people=0, days=1), "用餐人数必须为1到10人"),
        (UserPrefs(people=11, days=1), "用餐人数必须为1到10人"),
        (UserPrefs(people=2, days=0), "规划天数必须为1到14天"),
        (UserPrefs(people=2, days=15), "规划天数必须为1到14天"),
    ],
)
def test_graph_rejects_out_of_range_requests_before_planning(prefs, message):
    agent = FakeAgent([], {})
    with pytest.raises(ValueError, match=message):
        build_menu_graph().invoke({"agent": agent, "prefs": prefs})
    assert not agent.persisted
