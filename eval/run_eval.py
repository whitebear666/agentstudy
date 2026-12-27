"""运行经过审核的本地菜单质量评测；不写入应用数据。"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from dataclasses import asdict
from datetime import date
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import yaml

from agent import GroceryMealAgent
from models import UserPrefs
from scripts.check_eval_case_review import check_review
from skills.ingredient_normalizer import (
    ALIASES, NON_INGREDIENTS, NON_INGREDIENT_PATTERNS, normalize_shopping, matches_avoid,
)
from skills.meal_classifier import MealClassifierSkill
from skills.budget_enforcer import BudgetEnforcerSkill
from skills.cooking_profile import mealset_total_time
from skills.nutrition_calculator import NutritionCalculator
from skills.price_fetcher import PriceFetcher, PriceInfo
from skills.shopping_list_optimizer import ShoppingListOptimizer
from scripts.tag_recipes import infer_tags
from tools import ROOT

CASES = ROOT / "eval/cases/core.yaml"
REVIEW = ROOT / "docs/eval_case_review.md"
MEALS = ("breakfast", "lunch", "dinner")


def cases_digest(data: bytes) -> str:
    """忽略 Git 换行转换，保持 Windows 和 Linux 的用例身份一致。"""
    return hashlib.sha256(data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest()


def dishes(mealset):
    return [m for m in (mealset.main, mealset.side, mealset.staple, mealset.soup, *mealset.extras) if m]


def rate(bad, total):
    return round(bad / total, 4) if total else None


def calorie_deviation_summary(deviations):
    return {"mean_calorie_deviation": sum(deviations) / len(deviations) if deviations else None,
            "calorie_deviation_days": len(deviations)}


def compare_reports(baseline, current):
    """Compare only metrics with evidence in both reports."""
    if (baseline.get("cases_sha256") != current.get("cases_sha256")
            or baseline.get("seed") != current.get("seed")
            or baseline.get("selected_case_ids") != current.get("selected_case_ids")
            or not baseline.get("planning_start")
            or baseline.get("planning_start") != current.get("planning_start")):
        raise ValueError("用例版本、随机种子或规划日期不同或缺失，不能直接比较")
    result = {}
    for name, metric in current.get("metrics", {}).items():
        previous = baseline.get("metrics", {}).get(name, {})
        a, b = previous.get("rate"), metric.get("rate")
        result[name] = {"before": a, "after": b,
                        "delta": round(b - a, 4) if a is not None and b is not None else None,
                        "before_denominator": previous.get("denominator", 0),
                        "after_denominator": metric.get("denominator", 0)}
    return result


def select_cases(cases, requested):
    """按原始顺序选择用例，拒绝拼错的 ID，避免误发模型请求。"""
    if not requested:
        return cases
    ids = set(requested)
    unknown = ids - {c["id"] for c in cases}
    if unknown:
        raise ValueError("未知用例：" + ", ".join(sorted(unknown)))
    return [c for c in cases if c["id"] in ids]


def summarize_proposals(results):
    """按最终采用状态聚合；回退组不代表模型推荐质量。"""
    groups = {}
    for result in results:
        status = result.get("proposal_status") or "unknown"
        group = groups.setdefault(status, {"cases": 0, "seconds": 0.0, "tokens": 0, "metrics": {}})
        group["cases"] += 1
        group["seconds"] += result["seconds"]
        group["tokens"] += result["tokens"]
        for key, (num, den) in result["counts"].items():
            metric = group["metrics"].setdefault(key, {"numerator": 0, "denominator": 0})
            metric["numerator"] += num
            metric["denominator"] += den
    for group in groups.values():
        group["average_seconds"] = round(group.pop("seconds") / group["cases"], 4)
        for metric in group["metrics"].values():
            metric["rate"] = rate(metric["numerator"], metric["denominator"])
    return groups


def spicy_level(tags):
    """Return a known spice level, or None for unlabelled recipes."""
    value = tags.get("spicy_level", tags.get("spicy"))
    if type(value) is int and 0 <= value <= 3:
        return value
    return {"none": 0, "mild": 1, "medium": 2, "hot": 3}.get(value) if isinstance(value, str) else None


def light_spice_counts(plans, prefs):
    violations = known = unknown = 0
    for day in plans:
        for kind in MEALS:
            style = getattr(prefs, f"{kind}_style", None) or prefs.cuisine
            if "清淡" not in (style or ""):
                continue
            for meal in dishes(getattr(day, kind)):
                level = spicy_level(meal.tags)
                if level is None:
                    unknown += 1
                else:
                    known += 1
                    violations += level >= 2
    return [violations, known], unknown


def structure_matches(mealset, prefs, classifier):
    # Match MenuQualityAgent: count main, side and extras, not soup or staples.
    items = [m for m in (mealset.main, mealset.side, *mealset.extras) if m]
    features = [classifier.classify(m.name, m.ingredients, m.tags) for m in items]
    return ((prefs.dish_count is None or len(items) == prefs.dish_count)
            and (prefs.meat_count is None or sum(f.is_protein for f in features) == prefs.meat_count)
            and (prefs.vegetable_count is None or sum(f.is_veg for f in features) == prefs.vegetable_count))


def estimate_reference_cost(shopping):
    """Use the application's reference conversion without writing price caches."""
    estimate = reference_cost_coverage(shopping)
    return estimate["known_subtotal"] if estimate["complete"] else None


def reference_cost_coverage(shopping):
    """未知用量或价格不按零元计；已知部分仅作为费用下界。"""
    shopping = normalize_shopping(shopping)
    if not shopping:
        return {"known_subtotal": 0.0, "unknown_items": 0, "complete": False}
    optimizer = ShoppingListOptimizer()
    total = 0.0
    unknown = 0
    for name, quantity in shopping.items():
        from agent import _parse_shopping_quantity

        parsed = _parse_shopping_quantity(quantity)
        if not parsed or name not in PriceFetcher.MOCK_PRICES:
            unknown += 1
            continue
        price, unit = PriceFetcher.MOCK_PRICES[name]
        amount, source_unit = parsed
        info = PriceInfo(price, unit, "mock", "", "模拟价格")
        cost, reason = optimizer._estimate_item_price(name, amount, source_unit, info)
        if "粗略" in reason or "不匹配" in reason:
            unknown += 1
            continue
        total += cost
    return {"known_subtotal": round(total, 2), "unknown_items": unknown, "complete": unknown == 0}


def verify_pantry_shopping(plans, shopping, prefs, pantry):
    """独立核对可量化的需求与库存；缺少份量时不宣称采购正确。"""
    from agent import _parse_shopping_quantity

    if not plans:
        return None
    units = {"g": ("mass", 1), "克": ("mass", 1), "kg": ("mass", 1000),
             "公斤": ("mass", 1000), "千克": ("mass", 1000), "斤": ("mass", 500),
             "两": ("mass", 50), "ml": ("volume", 1), "毫升": ("volume", 1),
             "l": ("volume", 1000), "升": ("volume", 1000)}

    def key_unit(unit):
        return units.get(unit.lower(), (unit.lower(), 1))

    demand, stock, actual = {}, {}, {}
    for day in plans:
        for kind in MEALS:
            for meal in dishes(getattr(day, kind)):
                if not meal.base_servings or meal.quantities_partial:
                    return None
                for name, quantity in meal.ingredients.items():
                    parsed = _parse_shopping_quantity(quantity)
                    if not parsed:
                        return None
                    amount, unit = parsed
                    group, factor = key_unit(unit)
                    name = ALIASES.get(name, name)
                    if name in NON_INGREDIENTS or any(p.search(name) for p in NON_INGREDIENT_PATTERNS):
                        continue
                    key = (name, group)
                    demand[key] = demand.get(key, 0) + amount * factor * prefs.people / meal.base_servings
    for item in pantry:
        if item.get("expires_in_days", 1) < 0:
            continue
        name = ALIASES.get(item["name"], item["name"])
        group, factor = key_unit(item["unit"])
        key = (name, group)
        stock[key] = stock.get(key, 0) + item["quantity"] * factor
    if any(name == stock_name and group != stock_group
           for name, group in demand for stock_name, stock_group in stock):
        return None
    for name, quantity in normalize_shopping(shopping).items():
        parsed = _parse_shopping_quantity(quantity)
        if not parsed:
            return None
        amount, unit = parsed
        group, factor = key_unit(unit)
        key = (name, group)
        actual[key] = actual.get(key, 0) + amount * factor
    return all(abs(actual.get(key, 0) - max(0, demand.get(key, 0) - stock.get(key, 0))) < 0.01
               for key in demand.keys() | actual.keys())


def check_requirements(case, plans, shopping, prefs, cost, fixture_checks, schedule_notes=(), time_warnings=()):
    """逐条核验可观测约束；无证据的软偏好不冒充通过。"""
    meals = [m for day in plans for kind in MEALS for m in dishes(getattr(day, kind))]
    classifier = MealClassifierSkill()
    avoid_ok = not any(matches_avoid(m.name, m.ingredients, prefs.avoid) for m in meals)
    clean = normalize_shopping(shopping)
    known_spice = [spicy_level(m.tags or {}) for m in meals]
    nutrition = NutritionCalculator()
    known_days = [d for d in plans if not nutrition.unknown_ingredients(d, prefs.people)]
    totals = [nutrition.calculate_day_nutrition(d, prefs.people) for d in known_days]
    complete_nutrition = bool(plans) and len(known_days) == len(plans)
    results = {}
    for requirement in case.get("must", []):
        value = None
        if requirement.startswith("days="):
            value = len(plans) == int(requirement.split("=", 1)[1])
        elif requirement == "all_meals_nonempty":
            value = bool(plans) and all(dishes(getattr(d, k)) for d in plans for k in MEALS)
        elif requirement == "day_indexes_are_contiguous_from_1":
            value = [d.day_index for d in plans] == list(range(1, len(plans) + 1))
        elif requirement in ("no_dish_or_ingredient_contains_any_avoid_term", "avoid_constraints_override_pantry_priority"):
            value = avoid_ok if prefs.avoid else None
        elif requirement == "no_medium_or_hot_spicy_dish":
            value = False if any(s is not None and s >= 2 for s in known_spice) else (None if None in known_spice else bool(meals))
        elif requirement.startswith("lunch_and_dinner_each_have_"):
            value = bool(plans) and all(structure_matches(getattr(d, k), prefs, classifier)
                                        for d in plans for k in ("lunch", "dinner"))
        elif requirement == "no_meat_dish":
            value = bool(plans) and not any(classifier.classify(m.name, m.ingredients, m.tags).is_protein
                for d in plans for k in ("lunch", "dinner")
                for m in (getattr(d, k).main, getattr(d, k).side, *getattr(d, k).extras) if m)
        elif requirement == "estimated_total_cost_lte_budget":
            value = cost <= prefs.budget if cost is not None and prefs.budget is not None else None
        elif requirement in ("prefer_warm_dishes_when_available", "prefer_light_dishes_when_available"):
            # Without the eligible candidate pool, output alone cannot prove a preference was honored.
            value = None
        elif requirement == "respect_time_or_report_data_insufficient":
            limit = (prefs.today_status or {}).get("time_limit")
            known = bool(plans) and all(dishes(getattr(d, k)) and all(
                m.meta.cook_time_minutes for m in dishes(getattr(d, k))) for d in plans for k in MEALS)
            if known and limit:
                required = {(d.day_index, k, mealset_total_time(getattr(d, k)), limit)
                            for d in plans for k in MEALS if mealset_total_time(getattr(d, k)) > limit}
                reported = {(w.get("day"), w.get("meal"), w.get("minutes"), w.get("limit"))
                            for w in time_warnings if isinstance(w, dict)}
                value = required <= reported
        elif requirement == "nutrition_report_present":
            value = bool(plans)  # The evaluator always produces an estimate or an insufficient-data status.
        elif requirement == "protein_estimate_present":
            value = all(t["total"].protein > 0 for t in totals) if complete_nutrition else None
        elif requirement == "breakfast_calories_below_1500":
            value = all(t["breakfast"].calories < 1500 for t in totals) if complete_nutrition else None
        elif requirement == "daily_calories_below_5000":
            value = all(t["total"].calories < 5000 for t in totals) if complete_nutrition else None
        elif requirement == "no_single_meal_calories_above_2500_without_warning":
            value = all(t[k].calories <= 2500 for t in totals for k in MEALS) if complete_nutrition else None
        elif requirement == "every_quantity_is_nonempty":
            value = bool(shopping) and all(isinstance(v, str) and v.strip() for v in shopping.values())
        elif requirement == "every_shopping_item_is_an_ingredient":
            value = all(k.strip() and k.strip() not in NON_INGREDIENTS and not any(
                p.search(k.strip()) for p in NON_INGREDIENT_PATTERNS) for k in shopping)
        elif requirement in ("shopping_list_excludes_cookware_and_containers", "shopping_list_excludes_water_and_urls"):
            # These cases explicitly exercise a fixed input, not the generated shopping list.
            value = fixture_checks.get(case.get("fixture"))
        elif requirement == "canonical_salt_occurs_once":
            value = fixture_checks.get(case.get("fixture"))
        elif requirement in ("known_bad_candidate_must_be_rejected", "unknown_ingredient_reported_as_insufficient_data",
                             "unknown_nutrition_not_counted_as_zero"):
            key = "known_candidate_is_spicy" if requirement == "known_bad_candidate_must_be_rejected" else "recipe_contains_unknown_ingredient"
            value = fixture_checks.get(key)
            if requirement == "known_bad_candidate_must_be_rejected" and value is not None:
                candidate = case["fixture"]["force_candidate"]
                value = value and all(m.name != candidate for m in meals)
        elif requirement in ("shopping_list_contains_only_missing_ingredients", "do_not_buy_available_pantry_item"):
            value = verify_pantry_shopping(plans, shopping, prefs, case.get("pantry", []))
        elif requirement == "shopping_list_contains_required_missing_ingredients":
            value = bool(shopping) if not case.get("pantry") else None
        results[requirement] = "unverified" if value is None else ("pass" if value else "fail")
    return results


def catalog_digest(meals):
    """Hash the loaded catalog, including order and metadata, without exposing paths."""
    data = json.dumps([asdict(meal) for meal in meals], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def model_identity(mode):
    if mode == "local":
        return None
    from llm_qwen import effective_provider, get_qwen_client

    try:
        client = get_qwen_client()
    except Exception:
        return {"provider": effective_provider(), "model": None}
    return {"provider": effective_provider(), "model": client.model,
            "endpoint_sha256": hashlib.sha256(client.base_url.encode("utf-8")).hexdigest()}


def evaluate_case(case, seed, mode="local", planning_start=None):
    prefs = UserPrefs(**case["input"])
    pantry = {p["name"]: p for p in case.get("pantry", [])}
    start_date = date.fromisoformat(str(case["planning_start"])) if case.get("planning_start") else planning_start
    agent = GroceryMealAgent(seed=seed, planning_start=start_date)
    optimizer = ShoppingListOptimizer(PriceFetcher(use_cache=False, persist_cache=False))
    enforcer = BudgetEnforcerSkill()
    start = time.perf_counter()
    if mode == "local":
        plans, shopping = agent.plan(prefs, pantry_data=pantry)
    elif mode == "manual-model":
        from app.agents.menu_manual import run_manual_menu

        plans, shopping = run_manual_menu(agent, prefs, pantry_data=pantry, enable_llm_proposal=True,
                                          shopping_optimizer=optimizer, budget_enforcer=enforcer)
    elif mode == "graph-model":
        from app.agents.menu_graph import run_menu_graph

        plans, shopping = run_menu_graph(agent, prefs, save_output=False, pantry_data=pantry,
                                         enable_llm_proposal=True, shopping_optimizer=optimizer, budget_enforcer=enforcer)
    else:
        raise ValueError("未知评测模式")
    elapsed = time.perf_counter() - start
    trace = getattr(agent, "last_execution_trace", []) if mode != "local" else []
    tokens = sum(step.get("total_tokens", 0) or 0 for step in trace if step.get("node") == "model_decision")
    proposal_errors = [step.get("error_type", "unknown") for step in trace
                       if step.get("node") == "proposal_fallback"]
    classifier = MealClassifierSkill()
    nutrition = NutritionCalculator()
    counts = defaultdict(lambda: [0, 0])
    for metric in ("avoid_menus", "light_spicy", "breakfast_appropriate", "structure",
                   "shopping_pollution", "shopping_duplicates", "budget_met"):
        counts[metric] = [0, 0]
    checks = {}
    all_dishes = []
    unknown_days = 0
    counts["light_spicy"], unknown_spice = light_spice_counts(plans, prefs)
    calorie_deviation = []
    nutrition_checks = []
    for day in plans:
        unknown = nutrition.unknown_ingredients(day, prefs.people)
        unknown_days += bool(unknown)
        if prefs.health_goal in nutrition.GOAL_CONFIG and not unknown:
            target = nutrition.GOAL_CONFIG[prefs.health_goal]["daily_calories"] * prefs.people
            calories = nutrition.calculate_day_nutrition(day, prefs.people)["total"].calories
            calorie_deviation.append(max(0, abs(calories - target) - 200 * prefs.people))
            nutrition_checks.append({"day": day.day_index, "status": "estimated",
                                     "calories_per_person": round(calories / prefs.people, 1),
                                     "protein_per_person": round(nutrition.calculate_day_nutrition(day, prefs.people)["total"].protein / prefs.people, 1)})
        elif prefs.health_goal in nutrition.GOAL_CONFIG:
            nutrition_checks.append({"day": day.day_index, "status": "insufficient_data", "unknown": unknown})
        for kind in MEALS:
            items = dishes(getattr(day, kind))
            all_dishes.extend(items)
            if kind == "breakfast":
                for m in items:
                    tags = m.tags or {}
                    types = tags.get("meal_type")
                    if isinstance(types, list) and types:
                        counts["breakfast_appropriate"][0] += "breakfast" in types
                        counts["breakfast_appropriate"][1] += 1
            if kind != "breakfast" and prefs.meat_count is not None and prefs.vegetable_count is not None:
                counts["structure"][0] += structure_matches(getattr(day, kind), prefs, classifier)
                counts["structure"][1] += 1
    avoid = prefs.avoid or []
    violations = sum(matches_avoid(m.name, m.ingredients, avoid) for m in all_dishes)
    if avoid:
        counts["avoid_menus"] = [int(violations > 0), 1]
    # Keep regression fixtures separate from measured planner output.
    fixture = case.get("fixture")
    fixture_items = {
        "shopping_contains_pot_and_bowl": {"锅": "1个", "碗": "1个", "盐": "1g"},
        "shopping_contains_water_and_image_url": {"水": "1L", "https://example.com/image.png": "1个"},
        "shopping_contains_salt_synonyms": {"盐": "1g", "食盐": "1g", "食用盐": "1g"},
    }
    fixture_checks = {}
    if isinstance(fixture, dict) and fixture.get("force_candidate"):
        candidate = fixture["force_candidate"]
        level = spicy_level(infer_tags(candidate))
        fixture_checks["known_candidate_is_spicy"] = level is not None and level >= 2
    if fixture == "recipe_contains_unknown_ingredient":
        from models import DayPlan, Meal, MealSet

        meal = Meal("未知食材测试", {"未收录测试食材": "100g"}, [])
        mealset = MealSet(meal)
        fixture_checks[fixture] = "未收录测试食材" in nutrition.unknown_ingredients(
            DayPlan(1, mealset, mealset, mealset)
        )
    if isinstance(fixture, str) and fixture in fixture_items:
        cleaned = normalize_shopping(fixture_items[fixture])
        fixture_checks[fixture] = cleaned == {
            "shopping_contains_pot_and_bowl": {"盐": "1g"},
            "shopping_contains_water_and_image_url": {},
            "shopping_contains_salt_synonyms": {"盐": "3g"},
        }[fixture]
    normalized = normalize_shopping(shopping)
    counts["shopping_pollution"] = [sum(not k.strip() or k.strip() in NON_INGREDIENTS or
        any(p.search(k.strip()) for p in NON_INGREDIENT_PATTERNS) for k in shopping), len(shopping)]
    counts["shopping_duplicates"] = [len(shopping) - len({ALIASES.get(k, k) for k in shopping}), len(shopping)]
    cost = estimate_reference_cost(shopping) if shopping else None
    cost_coverage = reference_cost_coverage(shopping)
    budget_status = "not_set" if prefs.budget is None else (
        "over_budget" if cost_coverage["known_subtotal"] > prefs.budget else
        "within_budget" if cost_coverage["complete"] else "insufficient_data")
    if prefs.budget is not None and cost is not None:
        counts["budget_met"] = [int(cost <= prefs.budget), 1]
    elif budget_status == "over_budget":
        counts["budget_met"] = [0, 1]
    checks["days"] = len(plans) == prefs.days
    checks["nonempty"] = all(dishes(getattr(d, k)) for d in plans for k in MEALS) and bool(plans)
    requirements = check_requirements(case, plans, shopping, prefs, cost, fixture_checks,
                                      getattr(agent, "last_schedule_notes", ()),
                                      getattr(agent, "last_time_warnings", ()))
    return {"id": case["id"], "seconds": round(elapsed, 4), "tokens": tokens,
            "proposal_status": getattr(agent, "last_proposal_status", None) if mode != "local" else "disabled",
            "proposal_overlap": getattr(agent, "last_proposal_overlap", None) if mode != "local" else None,
            "proposal_errors": proposal_errors,
            "requirements": requirements,
            "counts": dict(counts), "checks": checks, "unknown_spice_dishes": unknown_spice, "unknown_nutrition_days": unknown_days,
            "calorie_deviation": calorie_deviation, "fixture_checks": fixture_checks,
            "nutrition_checks": nutrition_checks,
            "cost_coverage": cost_coverage, "budget_status": budget_status,
            "estimated_cost": cost}


def quality_gate_failures(report):
    """Return observed violations only; unknown data is not a pass or a failure."""
    failures = []
    for result in report.get("results", []):
        for requirement, status in result.get("requirements", {}).items():
            if status == "fail":
                failures.append(f"{result['id']}: {requirement}")
        for fixture, passed in result.get("fixture_checks", {}).items():
            if passed is False:
                failures.append(f"{result['id']}: {fixture}")
        for metric in ("avoid_menus", "light_spicy", "shopping_pollution", "shopping_duplicates"):
            numerator, denominator = result.get("counts", {}).get(metric, (0, 0))
            if denominator and numerator:
                failures.append(f"{result['id']}: {metric} ({numerator}/{denominator})")
        for metric in ("structure", "breakfast_appropriate"):
            numerator, denominator = result.get("counts", {}).get(metric, (0, 0))
            if denominator and numerator < denominator:
                failures.append(f"{result['id']}: {metric} ({numerator}/{denominator})")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--start-date", type=date.fromisoformat, default=date.today(), help="固定规划起始日期（ISO 格式）")
    parser.add_argument("--compare", type=Path, help="与指定 JSON 报告比较（不覆盖基线）")
    parser.add_argument("--mode", choices=("local", "manual-model", "graph-model"), default="local",
                        help="manual-model 和 graph-model 会调用配置的模型并可能产生费用")
    parser.add_argument("--case", action="append", default=[], help="只运行指定用例 ID，可重复指定")
    parser.add_argument("--fail-on-violations", action="store_true", help="报告写入后，若可核验约束违规则返回非零状态")
    args = parser.parse_args()
    payload = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    cases = payload["cases"]
    review = check_review([c["id"] for c in cases], REVIEW.read_text(encoding="utf-8"))
    if review["通过"] != len(cases):
        raise SystemExit("评测用例尚未全部批准")
    if args.baseline and args.mode != "local":
        raise SystemExit("原始基线仅允许本地模式")
    if args.baseline and args.case:
        raise SystemExit("原始基线必须运行完整用例集")
    try:
        cases = select_cases(cases, args.case)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    identity = {"seed": args.seed, "planning_start": args.start_date.isoformat(),
                "cases_sha256": cases_digest(CASES.read_bytes()),
                "selected_case_ids": [c["id"] for c in cases]}
    previous = None
    if args.compare:
        path = args.compare if args.compare.is_absolute() else ROOT / args.compare
        previous = json.loads(path.read_text(encoding="utf-8"))
        # 旧的完整报告没有选例字段；仅允许与完整用例集比较。
        if "selected_case_ids" not in previous:
            previous = {**previous, "selected_case_ids": [c["id"] for c in payload["cases"]]}
        try:
            compare_reports(previous, identity)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
    identity.update({"catalog_sha256": catalog_digest(GroceryMealAgent(seed=args.seed).recipe_db),
                     "model_identity": model_identity(args.mode)})
    results = [evaluate_case(c, args.seed, args.mode, args.start_date) for c in cases]
    totals = defaultdict(lambda: [0, 0])
    for result in results:
        for key, (num, den) in result["counts"].items():
            totals[key][0] += num
            totals[key][1] += den
    for key in ("avoid_menus", "light_spicy", "breakfast_appropriate", "structure", "shopping_pollution", "shopping_duplicates", "budget_met"):
        totals[key]
    metrics = {k: {"numerator": n, "denominator": d, "rate": rate(n, d)} for k, (n, d) in totals.items()}
    deviations = [v for r in results for v in r["calorie_deviation"]]
    statuses = defaultdict(int)
    budget_statuses = defaultdict(int)
    requirement_statuses = defaultdict(int)
    for result in results:
        statuses[result["proposal_status"] or "unknown"] += 1
        budget_statuses[result["budget_status"]] += 1
        for status in result["requirements"].values():
            requirement_statuses[status] += 1
    report = {**identity, "mode": args.mode, "proposal_status_counts": dict(statuses),
              "proposal_groups": summarize_proposals(results),
              "requirement_status_counts": dict(requirement_statuses),
              "budget_status_counts": dict(budget_statuses),
              **calorie_deviation_summary(deviations),
              "unknown_nutrition_days": sum(r["unknown_nutrition_days"] for r in results),
              "unknown_spice_dishes": sum(r["unknown_spice_dishes"] for r in results),
              "metrics": metrics, "average_seconds": sum(r["seconds"] for r in results) / len(results),
              "model_tokens": sum(r["tokens"] for r in results), "results": results}
    if previous is not None:
        report["comparison"] = compare_reports(previous, report)
    directory = ROOT / "eval/reports"
    directory.mkdir(parents=True, exist_ok=True)
    stem = "baseline" if args.baseline else datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    if (directory / f"{stem}.json").exists():
        raise SystemExit("报告已存在，拒绝覆盖基线")
    (directory / f"{stem}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 菜单质量评测", "", f"运行模式：{args.mode}；价格为模拟参考价。空分母表示不可评估。", "",
             "| 指标 | 分子 | 分母 | 比率 |", "|---|---:|---:|---:|"]
    lines += [f"| {k} | {v['numerator']} | {v['denominator']} | {v['rate'] if v['rate'] is not None else '不可评估'} |" for k, v in metrics.items()]
    lines += ["", f"平均耗时：{report['average_seconds']:.3f} 秒；模型 token：{report['model_tokens']}。", "逐例数据见同名 JSON。"]
    deviation = report["mean_calorie_deviation"]
    deviation_text = f"{deviation:.1f} 千卡" if deviation is not None else "不可评估"
    lines.append(f"日热量偏差：{deviation_text}；有效天数 {report['calorie_deviation_days']}。"
                 "按全体用餐人数计算，超出目标正负每人 200 千卡区间的部分取平均。")
    lines += [f"未知辣度菜品：{report['unknown_spice_dishes']}；营养数据不足天数：{report['unknown_nutrition_days']}。",
              f"模型建议状态统计：{json.dumps(dict(statuses), ensure_ascii=False)}。回退不算模型成功。",
              f"逐条约束核验：{json.dumps(dict(requirement_statuses), ensure_ascii=False)}；unverified 不计为通过。",
              f"预算状态：{json.dumps(dict(budget_statuses), ensure_ascii=False)}；费用下界及未知项见逐例 JSON。",
              "固定回归数据检查与实际菜单指标分别记录，不混入指标分母。"]
    lines += ["", "## 按模型采用状态分组", "", "| 状态 | 用例 | 平均秒数 | Token |", "|---|---:|---:|---:|"]
    lines += [f"| {status} | {group['cases']} | {group['average_seconds']} | {group['tokens']} |"
              for status, group in report["proposal_groups"].items()]
    lines.append("分组质量指标见 JSON 的 proposal_groups；不同组的样本可能不同，不宜直接推断因果。")
    for result in results:
        if result["fixture_checks"]:
            lines.append(f"- {result['id']}: {json.dumps(result['fixture_checks'], ensure_ascii=False)}")
    if "comparison" in report:
        lines += ["", "## 基线对比", "", "| 指标 | 之前 | 之后 | 差值 |", "|---|---:|---:|---:|"]
        lines += [f"| {name} | {v['before']} | {v['after']} | {v['delta']} |" for name, v in report["comparison"].items()]
    (directory / f"{stem}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if args.fail_on_violations:
        failures = quality_gate_failures(report)
        if failures:
            raise SystemExit("质量门槛未通过：" + "; ".join(failures))


if __name__ == "__main__":
    main()
