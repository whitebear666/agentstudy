from __future__ import annotations

import json

import pytest


def test_model_context_excludes_unrecognized_environment_data():
    from app.agents.menu_proposal import safe_today_status

    status = {"energy": "low", "time_limit": 20, "secret": "private",
              "environment": {"temperature_c": 28, "air_quality": "poor", "location": "private"}}
    assert safe_today_status(status) == {"energy": "low", "time_limit": 20,
                                        "environment": {"temperature_c": 28, "air_quality": "poor"}}
    assert safe_today_status({"energy": "private", "time_limit": -1}) == {}


def test_model_context_excludes_free_text_preferences():
    from app.agents.menu_proposal import safe_preference_context

    prefs = UserPrefs(cuisine="家常", breakfast_style="清淡", lunch_style="私人地址",
                      health_goal="私人病史", today_status={"energy": "low"}, dish_count=3,
                      meat_count=1, vegetable_count=2)
    assert safe_preference_context(prefs) == {
        "cuisine": "家常", "breakfast_style": "清淡", "today_status": {"energy": "low"},
        "dish_count": 3, "meat_count": 1, "vegetable_count": 2,
    }


def test_validation_feedback_only_contains_safe_constraints():
    from app.agents.menu_proposal import safe_validation_feedback

    prefs = UserPrefs(dish_count=3, meat_count=1, vegetable_count=2, avoid=["私人忌口"])
    assert safe_validation_feedback("荤菜数不符：私人菜名", prefs) == {
        "reason": "structure", "action": "重新选择餐次候选，满足本地数量要求",
        "dish_count": 3, "meat_count": 1, "vegetable_count": 2,
    }
    assert safe_validation_feedback("菜单包含忌口：私人忌口", prefs)["reason"] == "restriction"
    assert safe_validation_feedback("预算校验未通过：私人数据", prefs)["reason"] == "budget"


def test_proposal_overlap_counts_actual_meal_slots_without_claiming_causality():
    from app.agents.menu_graph import _validate_plan

    plan = _plan()
    name = plan.breakfast.main.name
    state = {"prefs": UserPrefs(days=1), "plans": [plan], "shopping": {},
             "candidate_rankings": {"1:breakfast": [name], "1:dinner": ["未采用菜品"]}}
    report = _validate_plan(state)["quality_report"]["proposal_overlap"]
    assert report["proposed_meal_slots"] == 2
    assert report["matched_meal_slots"] == 1
    assert "不证明" in report["note"]


def test_retry_returns_safe_validation_feedback_to_proposal(monkeypatch):
    calls = []

    class RetryAgent(FakeAgent):
        def plan(self, prefs, pantry_data=None, retry_index=0, candidate_rankings=None):
            if retry_index == 0:
                return [], {}
            return super().plan(prefs, pantry_data, retry_index, candidate_rankings)

    def proposal(agent, prefs, client, validation_feedback=None):
        calls.append(validation_feedback)
        return {"breakfast": ["西红柿炒蛋"]}, []

    monkeypatch.setattr("llm_qwen.get_qwen_client", lambda: object())
    monkeypatch.setattr("app.agents.menu_proposal.propose_recipe_rankings", proposal)
    agent = RetryAgent([_plan()], {})
    result = build_menu_graph().invoke({"agent": agent, "prefs": UserPrefs(days=1),
                                       "enable_llm_proposal": True, "save_output": False})
    assert len(calls) == 2
    assert calls[0] is None
    assert "菜单天数校验失败" in calls[1]
    assert result["quality_report"]["retry_count"] == 1


def test_replay_does_not_enable_model_from_environment(monkeypatch):
    from app.agents.menu_graph import replay_menu_graph

    monkeypatch.setenv("MEAL_AGENT_LLM_MENU_PROPOSAL", "1")
    monkeypatch.setattr("llm_qwen.get_qwen_client", lambda: pytest.fail("replay called model"))
    agent = FakeAgent([_plan()], {})
    result = replay_menu_graph(agent, UserPrefs(days=1))
    assert result["proposal_status"] == "disabled"
    assert not agent.persisted

from app.agents.menu_graph import analyze_menu_artifacts, build_menu_graph, replay_menu_graph, run_menu_graph, _traced_node
from models import DayPlan, Meal, MealSet, RecipeMeta, UserPrefs
from skills.budget_enforcer import BudgetEnforcerSkill
from skills.shopping_list_optimizer import ShoppingListOptimizer


def test_quality_rejects_avoided_ingredient_even_after_planning():
    from app.agents.quality_agent import MenuQualityAgent

    with pytest.raises(ValueError, match="忌口"):
        MenuQualityAgent().run(UserPrefs(days=1, avoid=["西红柿"]), [_plan()], {})


@pytest.mark.parametrize("proposal_status", ["disabled", "applied", "fallback"])
def test_budget_lower_bound_rejects_all_planning_paths(proposal_status):
    from app.agents.menu_graph import _validate_plan

    class Optimizer:
        def optimize(self, shopping, budget):
            return {"统计": {"是否超支": True, "估价完整": False, "已知小计": 25}}

    state = {"prefs": UserPrefs(days=1, budget=10), "plans": [_plan()], "shopping": {},
             "shopping_optimizer": Optimizer(), "proposal_status": proposal_status}
    result = _validate_plan(state)
    assert "预算校验未通过" in result["quality_error"]
    assert result["quality_report"]["valid"] is False


def test_unknown_budget_is_not_reported_as_pass_or_rejected():
    from app.agents.menu_graph import _validate_plan

    class Optimizer:
        def optimize(self, shopping, budget):
            return {"统计": {"是否超支": None, "估价完整": False, "已知小计": 2}}

    state = {"prefs": UserPrefs(days=1, budget=10), "plans": [_plan()], "shopping": {},
             "shopping_optimizer": Optimizer()}
    assert _validate_plan(state)["quality_error"] is None
from skills.price_fetcher import PriceFetcher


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
        self.attempts = []
        self.candidate_rankings = []
        recipe = _plan().dinner.main
        recipe.tags = {"meal_type": ["dinner"], "style": ["家常"]}
        self.recipe_db = [recipe]

    def _filter_recipes(self, avoid):
        return self.recipe_db

    def run(self, _path, report):
        self.report = report

    def plan(self, prefs, pantry_data=None, retry_index=0, candidate_rankings=None):
        self.attempts.append(retry_index)
        self.candidate_rankings.append(candidate_rankings)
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
    assert report["proposal_mode"] == "本地规则推荐"
    assert report["nutrition_by_day"][0]["day"] == 1
    assert "total" in report["nutrition_by_day"][0]
    assert "医疗建议" in report["nutrition_notice"]
    assert [event["node"] for event in result["execution_trace"]] == [
        "validate_request", "llm_proposal", "generate_plan", "quality_check", "nutrition_analysis",
        "budget_analysis", "persist_plan",
    ]
    assert all(event["status"] == "ok" and event["duration_ms"] >= 0 for event in result["execution_trace"])


def test_graph_uses_model_candidate_ranking_before_deterministic_composition(monkeypatch):
    class FakeClient:
        last_usage = {"total_tokens": 80, "input_tokens": 60, "output_tokens": 20, "source": "provider"}

        def __init__(self):
            self.responses = [
                {"type": "tool_call", "name": "search_recipes", "arguments": {"meal_type": "dinner", "limit": 2}},
                {"type": "final", "answer": json.dumps({"rankings": {
                    "breakfast": ["西红柿炒蛋"], "lunch": ["西红柿炒蛋"], "dinner": ["西红柿炒蛋"],
                }}, ensure_ascii=False)},
            ]

        def generate(self, prompt, system, temperature):
            return json.dumps(self.responses.pop(0), ensure_ascii=False)

    monkeypatch.setattr("llm_qwen.get_qwen_client", FakeClient)
    agent = FakeAgent([_plan()], {"西红柿": "2个"})
    result = build_menu_graph().invoke({
        "agent": agent, "prefs": UserPrefs(days=1), "save_output": False,
        "enable_llm_proposal": True,
    })
    assert agent.candidate_rankings[0]["dinner"] == ["西红柿炒蛋"]
    assert result["proposal_status"] == "applied"
    assert result["quality_report"]["proposal_overlap"]["proposed_meal_slots"] == 3
    assert result["quality_report"]["proposal_mode"] == "AI辅助候选排序；菜单由本地规则组合并校验"
    assert any(step.get("tool_name") == "search_recipes" for step in result["execution_trace"])


def test_graph_falls_back_to_local_planner_when_model_is_unavailable(monkeypatch):
    def no_model():
        raise RuntimeError("private provider detail")

    monkeypatch.setattr("llm_qwen.get_qwen_client", no_model)
    agent = FakeAgent([_plan()], {"西红柿": "2个"})
    result = build_menu_graph().invoke({
        "agent": agent, "prefs": UserPrefs(days=1), "save_output": False,
        "enable_llm_proposal": True,
    })
    assert agent.candidate_rankings[0] is None
    assert result["proposal_status"] == "fallback"
    assert result["quality_report"]["proposal_mode"] == "AI建议不可用，已回退本地规则"
    fallback = next(step for step in result["execution_trace"] if step["node"] == "proposal_fallback")
    assert fallback["error_type"] == "RuntimeError"
    assert "private provider detail" not in str(result["execution_trace"])


def test_model_cannot_skip_recipe_tool_and_invent_candidate_names(monkeypatch):
    class FinalOnlyClient:
        def generate(self, prompt, system, temperature):
            return json.dumps({"type": "final", "answer": json.dumps({
                "rankings": {"breakfast": ["西红柿炒蛋"], "lunch": [], "dinner": []},
            }, ensure_ascii=False)}, ensure_ascii=False)

    monkeypatch.setattr("llm_qwen.get_qwen_client", FinalOnlyClient)
    agent = FakeAgent([_plan()], {"西红柿": "2个"})
    result = build_menu_graph().invoke({
        "agent": agent, "prefs": UserPrefs(days=1), "save_output": False,
        "enable_llm_proposal": True,
    })
    assert result["proposal_status"] == "fallback"
    assert agent.candidate_rankings[0] is None
    assert any(step.get("error_type") == "PermissionError" for step in result["execution_trace"])


def test_model_rankings_are_limited_to_actual_search_results(monkeypatch):
    class SearchThenInventClient:
        def __init__(self):
            self.responses = [
                {"type": "tool_call", "name": "search_recipes", "arguments": {"keyword": "西红柿", "limit": 5}},
                {"type": "final", "answer": json.dumps({"rankings": {
                    "breakfast": ["西红柿炒蛋", "家常豆腐"], "lunch": [], "dinner": [],
                }}, ensure_ascii=False)},
            ]

        def generate(self, prompt, system, temperature):
            return json.dumps(self.responses.pop(0), ensure_ascii=False)

    monkeypatch.setattr("llm_qwen.get_qwen_client", SearchThenInventClient)
    agent = FakeAgent([_plan()], {"西红柿": "2个"})
    agent.recipe_db.append(Meal("家常豆腐", {"豆腐": "300g"}, ["煎熟"], tags={"meal_type": ["dinner"]}))
    result = build_menu_graph().invoke({
        "agent": agent, "prefs": UserPrefs(days=1), "save_output": False,
        "enable_llm_proposal": True,
    })
    assert result["proposal_status"] == "applied"
    assert result["candidate_rankings"]["breakfast"] == ["西红柿炒蛋"]


def test_menu_proposal_toggle_from_project_dotenv_is_applied(tmp_path, monkeypatch):
    class StaticClient:
        last_usage = {"total_tokens": 50, "source": "provider"}

        def __init__(self):
            self.responses = [
                {"type": "tool_call", "name": "search_recipes", "arguments": {"meal_type": "dinner"}},
                {"type": "final", "answer": json.dumps({"rankings": {
                    "breakfast": ["西红柿炒蛋"], "lunch": [], "dinner": ["西红柿炒蛋"],
                }}, ensure_ascii=False)},
            ]

        def generate(self, prompt, system, temperature):
            return json.dumps(self.responses.pop(0), ensure_ascii=False)

    monkeypatch.setattr("llm_qwen.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("llm_qwen.get_qwen_client", StaticClient)
    monkeypatch.delenv("MEAL_AGENT_LLM_MENU_PROPOSAL", raising=False)
    (tmp_path / ".env").write_text("MEAL_AGENT_LLM_MENU_PROPOSAL=1\n", encoding="utf-8")
    agent = FakeAgent([_plan()], {"西红柿": "2个"})

    run_menu_graph(agent, UserPrefs(days=1), save_output=False)

    assert agent.candidate_rankings[0]["dinner"] == ["西红柿炒蛋"]


def test_failed_graph_node_records_only_safe_error_metadata():
    agent = FakeAgent([], {})

    def fail(_state):
        raise ValueError("sensitive recipe or preference detail")

    with pytest.raises(ValueError):
        _traced_node("quality_check", fail)({"agent": agent})
    assert agent.last_execution_trace[0]["status"] == "error"
    assert agent.last_execution_trace[0]["error_type"] == "ValueError"
    assert "sensitive" not in str(agent.last_execution_trace)


def test_graph_retries_invalid_plan_with_a_different_candidate_window():
    class RetryAgent(FakeAgent):
        def plan(self, prefs, pantry_data=None, retry_index=0, candidate_rankings=None):
            self.attempts.append(retry_index)
            self.candidate_rankings.append(candidate_rankings)
            if retry_index == 0:
                return [], {}
            return [_plan()], {"西红柿": "2个"}

    agent = RetryAgent([], {})
    result = build_menu_graph().invoke({"agent": agent, "prefs": UserPrefs(days=1), "save_output": False})
    assert agent.attempts == [0, 1]
    assert result["quality_report"]["valid"] is True
    assert result["quality_report"]["retry_count"] == 1
    assert [item["node"] for item in result["execution_trace"]].count("generate_plan") == 2
    assert [item["node"] for item in result["execution_trace"]].count("prepare_retry") == 1


def test_graph_stops_after_bounded_quality_retries_without_persisting():
    agent = FakeAgent([], {})
    with pytest.raises(ValueError, match="菜单天数校验失败"):
        build_menu_graph().invoke({"agent": agent, "prefs": UserPrefs(days=1)})
    assert agent.attempts == [0, 1, 2]
    assert not agent.persisted


def test_replay_reuses_explicit_candidate_window_without_persisting():
    first_agent = FakeAgent([_plan()], {"西红柿": "2个"})
    second_agent = FakeAgent([_plan()], {"西红柿": "2个"})
    first = replay_menu_graph(first_agent, UserPrefs(days=1), retry_index=1)
    second = replay_menu_graph(second_agent, UserPrefs(days=1), retry_index=1)
    assert first["plans"][0].dinner.main.name == second["plans"][0].dinner.main.name
    assert first["quality_report"]["retry_count"] == 1
    assert not first_agent.persisted and not second_agent.persisted
    with pytest.raises(ValueError, match="候选窗口"):
        replay_menu_graph(first_agent, UserPrefs(days=1), retry_index=3)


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
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(tmp_path / "price_cache.json"))
    with pytest.raises(ValueError, match="预算校验未通过"):
        build_menu_graph().invoke({
            "agent": FakeAgent([_plan()], {"西红柿": "2个"}),
            "prefs": UserPrefs(days=1, budget=1),
            "shopping_optimizer": ShoppingListOptimizer(),
            "budget_enforcer": BudgetEnforcerSkill(),
            "save_output": False,
        })
    result = build_menu_graph().invoke({
        "agent": FakeAgent([_plan()], {"西红柿": "2个"}),
        "prefs": UserPrefs(days=1, budget=10),
        "shopping_optimizer": ShoppingListOptimizer(),
        "budget_enforcer": BudgetEnforcerSkill(),
        "save_output": False,
    })

    report = result["quality_report"]
    assert result["optimized_shopping"]["蔬菜"][0]["name"] == "西红柿"
    assert report["estimated_cost"] == 3.0
    assert report["estimated_over_budget"] is False
    assert report["budget_status"].startswith("模拟估价：预算内")
def test_graph_marks_health_assessment_incomplete_for_unknown_ingredients():
    unknown_meal = Meal("自制菜", {"家传香料粉": "1勺"}, ["混合"], RecipeMeta(1, 5, 4.0), base_servings=2)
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
    unknown_meal = Meal("自制菜", {"家传香料粉": "1勺"}, ["混合"], RecipeMeta(1, 5, 4.0), base_servings=2)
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
