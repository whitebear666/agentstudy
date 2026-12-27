"""离线回归测试模块。

作用：
    验证核心生成链路不依赖 Qwen API 也能创建输出文件，并覆盖烹饪
    时间/难度抽取逻辑。

关联模块：
    agent.py 是主要被测对象。
    skills/cooking_profile.py 提供时间和难度抽取能力。
"""

# tests/test_agent_offline.py
#这里是离线测试
from __future__ import annotations

import json
import os
from datetime import date

import agent as agent_module
from agent import GroceryMealAgent
from models import Meal, MealSet, RecipeMeta, UserPrefs
from prefs_extractor import extract_prefs_update_local
from skills.cooking_profile import build_mealset_timeline, build_recipe_meta, mealset_total_time
from skills.recipe_quality import clean_recipe_object
from skills.price_fetcher import PriceFetcher
from skills.meal_classifier import MealClassifierSkill
from skills.meal_composer import CandidateMeal


def test_no_safe_fallback_rejects_instead_of_reintroducing_avoided_food():
    import pytest
    from models import UserPrefs

    planner = GroceryMealAgent(seed=1)
    planner.recipe_db = []
    with pytest.raises(ValueError, match="忌口"):
        planner.plan(UserPrefs(days=1, avoid=["鸡蛋", "鸡胸肉"]))


def test_mixed_protein_vegetable_dish_counts_once_as_protein():
    features = MealClassifierSkill().classify("西红柿炒蛋", {"鸡蛋": "2个", "西红柿": "1个"})

    assert features.is_protein is True
    assert features.is_veg is False


def test_ai_candidate_rankings_only_reorder_existing_local_candidates():
    first = Meal("西红柿炒蛋", {"鸡蛋": "2个"}, ["炒熟"])
    second = Meal("家常豆腐", {"豆腐": "300g"}, ["煎熟"])
    ranked = GroceryMealAgent._rank_candidate_pool([first, second], ["家常豆腐", "未入库菜"])
    assert [meal.name for meal in ranked] == ["家常豆腐", "西红柿炒蛋"]


def test_daily_rankings_are_applied_to_matching_meal_only():
    planner = GroceryMealAgent(seed=42, planning_start=date(2026, 12, 26))
    captured = []
    original = planner.composer.compose_mealset

    def compose(**kwargs):
        captured.append([c.meal.name for c in kwargs["candidates"]])
        return original(**kwargs)

    planner.composer.compose_mealset = compose
    planner.plan(UserPrefs(days=2), pantry_data={})
    baseline = list(captured)
    target = baseline[4][-1]
    captured.clear()
    planner.plan(UserPrefs(days=2), pantry_data={}, candidate_rankings={"2:lunch": [target]})
    assert captured[4][0] == target
    assert captured[1] == baseline[1]


def test_recently_eaten_dishes_are_excluded_when_an_alternative_exists():
    planner = object.__new__(GroceryMealAgent)
    eaten = Meal("清蒸鱼", {}, [])
    alternative = Meal("番茄炒蛋", {}, [])

    remaining = planner._avoid_recent_and_feedback([eaten, alternative], ["清蒸鱼"], None)
    all_recent_fallback = planner._avoid_recent_and_feedback([eaten], ["清蒸鱼"], None)

    assert [meal.name for meal in remaining] == ["番茄炒蛋"]
    assert [meal.name for meal in all_recent_fallback] == ["清蒸鱼"]


def test_weekday_dinner_candidates_use_only_known_quick_recipes():
    quick = CandidateMeal(Meal("快手菜", {}, [], meta=RecipeMeta(cook_time_minutes=15)), {})
    slow = CandidateMeal(Meal("慢炖菜", {}, [], meta=RecipeMeta(cook_time_minutes=45)), {})
    unknown = CandidateMeal(Meal("时间未知", {}, [], meta=RecipeMeta()), {})

    assert GroceryMealAgent._weekday_dinner_candidates([slow, quick, unknown]) == [quick]
    assert GroceryMealAgent._weekday_dinner_candidates([slow, unknown]) == []


def test_dinner_schedule_uses_quick_pool_on_weekdays_and_regular_pool_on_weekends():
    quick = [CandidateMeal(Meal("快手菜", {}, [], meta=RecipeMeta(cook_time_minutes=15)), {})]
    regular = quick + [CandidateMeal(Meal("周末慢菜", {}, [], meta=RecipeMeta(cook_time_minutes=60)), {})]

    assert GroceryMealAgent._dinner_candidates_for_date(date(2026, 7, 6), quick, regular) == quick
    assert GroceryMealAgent._dinner_candidates_for_date(date(2026, 7, 4), quick, regular) == regular


def test_mock_environment_changes_local_recipe_ranking():
    planner = object.__new__(GroceryMealAgent)
    smoky = Meal("爆炒牛肉", {}, [], meta=RecipeMeta(cook_time_minutes=15, difficulty=2))
    steamed = Meal("清蒸鱼", {}, [], meta=RecipeMeta(cook_time_minutes=15, difficulty=2))

    ranked = planner._prefer_by_today_status([smoky, steamed], {
        "environment": {"temperature_c": 30, "humidity_percent": 80, "air_quality": "poor", "source": "mock"},
    })
    assert [meal.name for meal in ranked] == ["清蒸鱼", "爆炒牛肉"]


def test_shopping_quantity_scales_only_known_recipe_servings():
    assert agent_module._scale_ingredient_quantity("300g", 4, 2) == "600g"
    assert agent_module._scale_ingredient_quantity("2个", 3, 2) == "3个"
    assert agent_module._scale_ingredient_quantity("少许", 4, 2) == "数据不足（原菜谱：少许）"
    assert agent_module._scale_ingredient_quantity("300g", 4, None) == "数据不足（原菜谱：300g）"


def test_pantry_subtracts_only_convertible_quantities():
    shopping = {"鸡蛋": "5个", "鸡肉": "600g", "盐": "数据不足（原菜谱：适量）", "土豆": "2个"}
    pantry = {
        "鸡蛋": {"quantity": 2, "unit": "个"},
        "鸡肉": {"quantity": 1, "unit": "斤"},
        "盐": {"quantity": 1, "unit": "袋"},
        "土豆": {"quantity": 1, "unit": "kg"},
    }
    assert agent_module._subtract_pantry(shopping, pantry) == {
        "鸡蛋": "3个", "鸡肉": "100g", "盐": shopping["盐"], "土豆": "2个",
    }
    assert agent_module._subtract_pantry({"鸡蛋": "2个"}, {"鸡蛋": {"quantity": 3, "unit": "个"}}) == {}
    assert agent_module._subtract_pantry({"鸡蛋": "2个"}, {"鸡蛋": None}) == {"鸡蛋": "2个"}


def test_expired_pantry_does_not_reduce_shopping():
    from datetime import date

    pantry = {"鸡蛋": {"quantity": 5, "unit": "个", "expiry_date": "2026-01-01"}}
    assert agent_module._subtract_pantry({"鸡蛋": "2个"}, pantry, date(2026, 1, 2)) == {"鸡蛋": "2个"}


def test_agent_run_creates_outputs(tmp_path, monkeypatch):
    monkeypatch.setenv("MEAL_AGENT_RECIPE_FILE", str(agent_module.ROOT / "data" / "recipes_tagged.json"))
    monkeypatch.setattr(agent_module, "ROOT", tmp_path)
    monkeypatch.setattr("tools.ROOT", tmp_path)
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(tmp_path / "data" / "price_cache.json"))

    # 确保 data/fridge.json 可读：把仓库 data 目录映射过来
    # 这里假设你 agent.py 里是读取相对路径 data/fridge.json（如果不是，你告诉我我再改）
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    with open(tmp_path / "data" / "fridge.json", "w", encoding="utf-8") as f:
        json.dump({"items": ["鸡蛋", "米"]}, f, ensure_ascii=False)

    (tmp_path / "output").mkdir(parents=True, exist_ok=True)

    prefs = UserPrefs(
        people=2,
        days=3,
        budget=150,
        avoid=["香菜"],
        cuisine="家常",
        has_kitchen=True,
    )

    agent = GroceryMealAgent()
    agent.run(prefs)

    assert (tmp_path / "output" / "meal_plan.md").exists()
    assert (tmp_path / "output" / "shopping_list.json").exists()
    assert (tmp_path / "output" / "shopping_list_optimized.json").exists()
    with open(tmp_path / "output" / "quality_report.json", "r", encoding="utf-8") as f:
        report = json.load(f)
    assert report["estimated_cost"] >= 0
    assert report["price_basis"] == "模拟参考价，非实时门店报价"
    assert report["budget_status"].startswith(("模拟估价：", "估价数据不足"))

    with open(tmp_path / "output" / "shopping_list.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    assert isinstance(data, dict)
    assert "items" in data
    assert isinstance(data["items"], dict)
    assert "categories" in data
    assert isinstance(data["categories"], dict)


def test_cooking_profile_extracts_time_and_difficulty():
    meta = build_recipe_meta(
        "清蒸鲈鱼",
        [
            "清蒸鲈鱼做法简单，从备料到出锅大约需要 30 分钟。",
            "预估烹饪难度：★★★",
        ],
        {"method": ["蒸"]},
    )

    assert meta.difficulty == 3
    assert meta.cook_time_minutes == 30
    assert meta.time_source == "parsed"
    assert meta.score is not None


def test_cooking_profile_prefers_total_time_over_step_timer():
    meta = build_recipe_meta(
        "红烧鱼",
        [
            "从备料到出锅，大约需要 40 分钟。",
            "3-4 分钟后翻面。",
            "预估烹饪难度：★★★★",
        ],
        {"method": ["炖"]},
    )

    assert meta.difficulty == 4
    assert meta.cook_time_minutes == 40


def test_local_prefs_extracts_dish_shape():
    partial = extract_prefs_update_local("2个人，每餐3道菜，一荤两素，预算150")

    assert partial["people"] == 2
    assert partial["dish_count"] == 3
    assert partial["meat_count"] == 1
    assert partial["vegetable_count"] == 2
    assert partial["budget"] == 150


def test_timeline_overlaps_waiting_time():
    stew = Meal(
        name="土豆炖鸡",
        ingredients={"鸡肉": "300g"},
        steps=["炖煮到软烂，大约需要45分钟"],
        meta=build_recipe_meta("土豆炖鸡", ["炖煮到软烂，大约需要45分钟"], {"method": ["炖"]}),
    )
    stir = Meal(
        name="清炒青菜",
        ingredients={"青菜": "300g"},
        steps=["洗菜切菜后快炒，大约需要15分钟"],
        meta=build_recipe_meta("清炒青菜", ["洗菜切菜后快炒，大约需要15分钟"], {"method": ["炒"]}),
    )
    mealset = MealSet(main=stew, side=stir)

    assert mealset_total_time(mealset) < 60
    titles = [item.title for item in build_mealset_timeline(mealset)]
    assert any("等待时间" in title or "洗切" in title for title in titles)


def test_today_status_changes_recipe_ranking():
    agent = GroceryMealAgent(seed=0)
    quick = Meal("快手青菜", {"青菜": "200g"}, ["快炒"], RecipeMeta(1, 15, 4.0))
    elaborate = Meal("慢炖牛肉", {"牛肉": "300g"}, ["慢炖"], RecipeMeta(5, 60, 4.5))

    tired = agent._prefer_by_today_status(
        [elaborate, quick], {"energy": "low", "time_limit": 20, "appetite": "light"}
    )
    energetic = agent._prefer_by_today_status(
        [quick, elaborate], {"energy": "high", "time_limit": 90, "appetite": "any"}
    )

    assert tired[0].name == "快手青菜"
    assert energetic[0].name == "慢炖牛肉"


def test_weather_context_changes_recipe_ranking_without_city_data():
    agent = GroceryMealAgent(seed=0)
    soup = Meal("番茄鸡蛋汤", {"番茄": "1个"}, ["煮汤"], RecipeMeta(1, 20, 4.0))
    salad = Meal("凉拌黄瓜", {"黄瓜": "1根"}, ["凉拌"], RecipeMeta(1, 10, 4.0))
    cold = agent._prefer_by_today_status([salad, soup], {"weather": "rain", "temperature_c": 8})
    hot = agent._prefer_by_today_status([soup, salad], {"weather": "clear", "temperature_c": 34})
    assert cold[0].name == "番茄鸡蛋汤"
    assert hot[0].name == "凉拌黄瓜"


def test_recipe_quality_cleans_noise_and_enriches_tags():
    cleaned = clean_recipe_object(
        {
            "name": "  1. 清蒸鲈鱼  ",
            "ingredients": {"鲈鱼": "1条", "步骤": "不要", "葱": "少许"},
            "steps": [
                "1. 鲈鱼处理干净，放葱姜。",
                "![image](http://example.com/a.jpg)",
                "预计卡路里：300",
                "上锅清蒸 12 分钟。",
            ],
        }
    )

    assert cleaned is not None
    assert cleaned["name"] == "清蒸鲈鱼"
    assert "步骤" not in cleaned["ingredients"]
    assert cleaned["steps"] == ["鲈鱼处理干净，放葱姜。", "上锅清蒸 12 分钟。"]
    assert "蒸" in cleaned["tags"]["method"]
    assert "清淡" in cleaned["tags"]["style"]


def test_agent_prefers_expiring_pantry_ingredients(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_module, "ROOT", tmp_path)
    monkeypatch.setattr("tools.ROOT", tmp_path)
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(tmp_path / "data" / "price_cache.json"))
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    with open(tmp_path / "data" / "recipes_tagged.json", "w", encoding="utf-8") as f:
        json.dump(
            [
                {
                    "name": "牛肉小炒",
                    "ingredients": {"牛肉": "200g", "青椒": "1个"},
                    "steps": ["牛肉切片，青椒切块。", "热锅快炒 10 分钟。"],
                    "tags": {"meal_type": ["lunch", "dinner"], "method": ["炒"], "style": ["家常"]},
                },
                {
                    "name": "鸡蛋炒虾仁",
                    "ingredients": {"鸡蛋": "2个", "虾仁": "150g"},
                    "steps": ["鸡蛋打散，虾仁处理干净。", "下锅炒熟。"],
                    "tags": {"meal_type": ["lunch", "dinner"], "method": ["炒"], "style": ["家常"]},
                },
            ],
            f,
            ensure_ascii=False,
        )
    from datetime import date, timedelta
    with open(tmp_path / "data" / "pantry.json", "w", encoding="utf-8") as f:
        json.dump({"鸡蛋": {"name": "鸡蛋", "quantity": 2, "unit": "个", "expiry_date": (date.today() + timedelta(days=2)).isoformat()}}, f, ensure_ascii=False)

    agent = GroceryMealAgent()
    plans, _ = agent.plan(UserPrefs(people=2, days=1, cuisine="家常", dish_count=1, meat_count=1, vegetable_count=0))
    names = [
        meal.name
        for mealset in (plans[0].breakfast, plans[0].lunch, plans[0].dinner)
        for meal in (mealset.main, mealset.side, mealset.staple, mealset.soup)
        if meal
    ]

    assert "鸡蛋炒虾仁" in names
