from datetime import date

from agent import GroceryMealAgent
from models import Meal, MealSet, RecipeMeta, UserPrefs
from skills.meal_composer import CandidateMeal
from eval.run_eval import check_requirements
from models import DayPlan


def meal(name, minutes, difficulty=2):
    return Meal(name, {"白菜": "100g"}, ["洗菜", "煮熟"], RecipeMeta(difficulty, minutes))


def test_weather_and_time_change_candidate_order():
    agent = GroceryMealAgent(seed=42)
    plain, soup, light = meal("家常菜", 40, 4), meal("白菜汤", 15), meal("凉拌白菜", 10)
    assert agent._prefer_by_today_status([plain, soup], {"temperature_c": 2})[0] == soup
    assert agent._prefer_by_today_status([plain, light], {"temperature_c": 34})[0] == light
    assert agent._prefer_by_today_status([plain, light], {"time_limit": 20, "energy": "low"})[0] == light


def test_weekday_dinner_uses_whole_meal_time_and_warns_if_unavoidable():
    agent = GroceryMealAgent(seed=42)
    slow, fast = meal("慢菜", 40), meal("快菜", 10)
    agent.composer.compose_mealset = lambda **kw: MealSet(kw["candidates"][0].meal)
    candidates = [CandidateMeal(m, {}) for m in (slow, fast)]
    result = agent._compose_dinner(UserPrefs(), candidates, set(), {}, True)
    assert result.main == fast
    agent._compose_dinner(UserPrefs(), candidates[:1], set(), {}, True)
    assert any("整餐20分钟" in note for note in agent.last_schedule_notes)
    assert agent._dinner_candidates_for_date(date(2026, 12, 26), [], candidates) == candidates


def test_time_requirement_needs_actual_time_or_explicit_warning():
    slow = MealSet(meal("慢菜", 40))
    days = [DayPlan(1, slow, slow, slow)]
    case = {"must": ["respect_time_or_report_data_insufficient"]}
    prefs = UserPrefs(days=1, today_status={"time_limit": 20})
    key = case["must"][0]
    assert check_requirements(case, days, {}, prefs, None, {})[key] == "fail"
    assert check_requirements(case, days, {}, prefs, None, {}, ["部分整餐预计时间超过今日可用时间"])[key] == "fail"
    from skills.cooking_profile import mealset_total_time
    minutes = mealset_total_time(slow)
    warnings = [{"day": 1, "meal": kind, "minutes": minutes, "limit": 20}
                for kind in ("breakfast", "lunch", "dinner")]
    assert check_requirements(case, days, {}, prefs, None, {}, time_warnings=warnings[:2])[key] == "fail"
    assert check_requirements(case, days, {}, prefs, None, {}, time_warnings=warnings)[key] == "pass"
    warnings[0]["day"] = 2
    assert check_requirements(case, days, {}, prefs, None, {}, time_warnings=warnings)[key] == "fail"


def test_time_warnings_reset_for_each_plan():
    agent = GroceryMealAgent(seed=42)
    agent.plan(UserPrefs(days=1, today_status={"time_limit": 1}), pantry_data={})
    assert agent.last_time_warnings
    assert all(w["day"] == 1 and w["minutes"] > w["limit"] for w in agent.last_time_warnings)
    agent.plan(UserPrefs(days=1), pantry_data={})
    assert agent.last_time_warnings == []


def test_weekday_dinner_warns_when_structure_search_falls_back():
    agent = GroceryMealAgent(seed=42)
    slow = meal("慢菜", 40)
    agent.composer.compose_mealset = lambda **kw: MealSet(kw["candidates"][0].meal)
    result = agent._compose_dinner(UserPrefs(dish_count=3), [CandidateMeal(slow, {})], set(), {}, True)
    assert result.main == slow
    assert any("整餐20分钟" in note for note in agent.last_schedule_notes)
