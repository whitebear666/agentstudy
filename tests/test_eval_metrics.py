from eval.run_eval import dishes, rate, spicy_level, light_spice_counts, structure_matches, estimate_reference_cost, compare_reports, select_cases, cases_digest, check_requirements, verify_pantry_shopping
from models import DayPlan, Meal, MealSet, UserPrefs
from skills.meal_classifier import MealClassifierSkill
import pytest


def test_case_digest_is_independent_of_checkout_line_endings():
    assert cases_digest(b"cases:\n  - id: one\n") == cases_digest(b"cases:\r\n  - id: one\r\n")
    assert cases_digest(b"one\n") != cases_digest(b"two\n")


def test_comparison_rejects_different_cases_and_preserves_missing_metrics():
    before = {"cases_sha256": "a", "seed": 1, "planning_start": "2026-12-21", "metrics": {"budget": {"rate": None, "denominator": 0}}}
    after = {"cases_sha256": "a", "seed": 1, "planning_start": "2026-12-21", "metrics": {"budget": {"rate": 0.5, "denominator": 2}}}
    assert compare_reports(before, after)["budget"]["delta"] is None
    with pytest.raises(ValueError):
        compare_reports(before, {**after, "seed": 2})
    with pytest.raises(ValueError):
        compare_reports(before, {**after, "selected_case_ids": ["one"]})
    with pytest.raises(ValueError):
        compare_reports(before, {**after, "planning_start": "2026-12-22"})
    with pytest.raises(ValueError):
        compare_reports({"seed": 1}, {"seed": 1})


def test_case_selection_preserves_order_and_rejects_unknown_ids():
    cases = [{"id": "one"}, {"id": "two"}, {"id": "three"}]
    assert select_cases(cases, ["three", "one", "one"]) == [cases[0], cases[2]]
    assert select_cases(cases, []) == cases
    with pytest.raises(ValueError, match="未知用例"):
        select_cases(cases, ["missing"])


def test_requirements_distinguish_failure_and_missing_evidence():
    meal = Meal("香菜拌菜", {"香菜": "10g"}, [], tags={"spicy": "unknown"})
    mealset = MealSet(meal)
    plans = [DayPlan(1, mealset, mealset, mealset)]
    case = {"must": ["days=1", "no_dish_or_ingredient_contains_any_avoid_term",
                     "no_medium_or_hot_spicy_dish", "prefer_warm_dishes_when_available",
                     "estimated_total_cost_lte_budget"]}
    result = check_requirements(case, plans, {}, UserPrefs(days=1, avoid=["香菜"], budget=100), None, {})
    assert result == {"days=1": "pass", "no_dish_or_ingredient_contains_any_avoid_term": "fail",
                      "no_medium_or_hot_spicy_dish": "unverified", "prefer_warm_dishes_when_available": "unverified",
                      "estimated_total_cost_lte_budget": "unverified"}
from skills.ingredient_normalizer import normalize_shopping
from eval.run_eval import reference_cost_coverage
from eval.run_eval import summarize_proposals


def test_proposal_metrics_do_not_mix_fallback_with_applied():
    groups = summarize_proposals([
        {"proposal_status": "applied", "seconds": 2, "tokens": 100, "counts": {"x": [1, 2]}},
        {"proposal_status": "fallback", "seconds": 4, "tokens": 20, "counts": {"x": [0, 3]}},
    ])
    assert groups["applied"]["metrics"]["x"]["rate"] == 0.5
    assert groups["fallback"]["metrics"]["x"]["rate"] == 0
    assert groups["fallback"]["tokens"] == 20


def test_partial_cost_is_not_a_complete_estimate():
    coverage = reference_cost_coverage({"鸡蛋": "2个", "未知食材": "适量"})
    assert coverage["known_subtotal"] > 0
    assert coverage["unknown_items"] == 1
    assert not coverage["complete"]
    assert estimate_reference_cost({"鸡蛋": "2个", "未知食材": "适量"}) is None


def test_rates_do_not_invent_empty_denominators():
    assert rate(0, 0) is None
    assert rate(1, 4) == 0.25


def test_reference_cost_requires_known_prices_and_units():
    assert estimate_reference_cost({}) is None
    assert estimate_reference_cost({"未定价食材": "1个"}) is None
    assert estimate_reference_cost({"鸡蛋": "2个"}) is not None


def test_spice_labels_preserve_unknowns():
    assert spicy_level({"spicy": "medium"}) == 2
    assert spicy_level({"spicy": "none"}) == 0
    assert spicy_level({"spicy": "unknown"}) is None
    assert spicy_level({"spicy_level": True}) is None


def test_dinner_light_does_not_score_other_meals():
    hot = Meal("辣菜", {}, [], tags={"spicy": "hot"})
    unknown = Meal("未知菜", {}, [], tags={"spicy": "unknown"})
    day = DayPlan(1, MealSet(hot), MealSet(hot), MealSet(unknown))
    assert light_spice_counts([day], UserPrefs(dinner_style="清淡")) == ([0, 0], 1)
    assert light_spice_counts([day], UserPrefs(cuisine="清淡")) == ([2, 2], 1)
    assert light_spice_counts([day], UserPrefs(breakfast_style="清淡", lunch_style="清淡")) == ([2, 2], 0)
    assert light_spice_counts([day], UserPrefs(cuisine="清淡", lunch_style="川菜")) == ([1, 1], 1)


def test_structure_excludes_soup_and_staples():
    meat = Meal("炒鸡肉", {"鸡肉": "200g"}, [])
    veg = Meal("清炒白菜", {"白菜": "1个"}, [])
    soup = Meal("鸡汤", {"鸡肉": "100g"}, [])
    staple = Meal("米饭", {"大米": "100g"}, [])
    mealset = MealSet(meat, side=veg, soup=soup, staple=staple)
    prefs = UserPrefs(dish_count=2, meat_count=1, vegetable_count=1)
    assert structure_matches(mealset, prefs, MealClassifierSkill())


def test_dishes_include_extras_without_empty_slots():
    main = Meal("豆腐", {"豆腐": "1块"}, [])
    extra = Meal("青菜", {"青菜": "1个"}, [])
    assert dishes(MealSet(main, extras=[extra])) == [main, extra]


def test_dirty_shopping_fixture_is_cleaned():
    assert normalize_shopping({"锅": "1个", "盐": "1g", "食盐": "2g"}) == {"盐": "3g"}

def test_pantry_shopping_verifies_quantities_without_assuming_unknowns():
    meal = Meal("蒸蛋", {"鸡蛋": "2个"}, ["蒸熟"], base_servings=2)
    day = DayPlan(1, MealSet(meal), MealSet(meal), MealSet(meal))
    pantry = [{"name": "鸡蛋", "quantity": 2, "unit": "个"}]
    prefs = UserPrefs(people=2, days=1)
    assert verify_pantry_shopping([day], {"鸡蛋": "4个"}, prefs, pantry) is True
    assert verify_pantry_shopping([day], {}, prefs, pantry) is False
    meal.base_servings = None
    assert verify_pantry_shopping([day], {}, prefs, pantry) is None
