"""API layer regression tests.

Role:
    Verifies the FastAPI bridge used by the React frontend without requiring an
    HTTP test client dependency.

Related modules:
    api_server.py exposes structured generation and recipe shopping endpoints.
    agent.py writes the output artifacts read by the frontend.
"""

from __future__ import annotations

import os

import api_server
import agent as agent_module
import database
import pytest
from fastapi.testclient import TestClient
from skills.price_fetcher import PriceFetcher


def _isolate_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(api_server, "ROOT", tmp_path)
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(tmp_path / "data" / "price_cache.json"))
    monkeypatch.setattr(api_server, "_default_controller", api_server.AgentController())
    monkeypatch.setattr(api_server._default_controller, "output_dir", tmp_path / "output")
    monkeypatch.setattr(api_server._default_controller.agent, "output_dir", tmp_path / "output")
    monkeypatch.setattr(agent_module, "ROOT", tmp_path)
    monkeypatch.setattr("tools.ROOT", tmp_path)
    monkeypatch.setattr(api_server, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(api_server, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(api_server.database, "DB_PATH", tmp_path / "instance" / "test.db")
    api_server._controllers.clear()
    api_server.database.initialize_database()
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)


def test_recipe_shopping_supports_exact_and_fuzzy_names():
    first = api_server.controller.agent.recipe_db[0]
    fuzzy = first.name[-2:]

    exact = api_server.recipe_shopping(api_server.RecipeShoppingRequest(names=[first.name]))
    fuzzy_result = api_server.recipe_shopping(api_server.RecipeShoppingRequest(names=[fuzzy]))

    assert exact["items"]
    assert fuzzy_result["items"]
    assert first.name in fuzzy_result["matched"]
    assert fuzzy_result["missing"] == []


def test_position_feedback_requires_owned_matching_menu(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={"email": "position@example.test", "password": "synthetic-password"})
        user = client.get("/api/auth/me").json()["user"]
        history = database.add_menu_history(user["id"], "菜单", {"menu": [{"day": 1, "meals": {
            "dinner": {"parts": {"main": {"name": "清蒸鱼"}}}
        }}]})
        payload = {"recipe_name": "清蒸鱼", "feedback_type": "ate", "history_id": history,
                   "day_index": 1, "meal_type": "dinner", "part_type": "main"}
        assert client.post("/api/recipes/feedback", json=payload).status_code == 200
        assert client.post("/api/recipes/feedback", json=payload).status_code == 200
        assert database.menu_adoption_stats(user["id"])["adopted"] == 1
        client.post("/api/auth/register", json={"email": "other-position@example.test", "password": "synthetic-password"})
        assert client.post("/api/recipes/feedback", json=payload).status_code == 422


def test_custom_recipe_is_saved_and_available_for_shopping(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    saved = api_server.custom_recipe(
        api_server.CustomRecipeRequest(
            name="我家土豆烧肉",
            ingredients={"土豆": "2个", "五花肉": "300g"},
            steps=["土豆切块", "五花肉煸香后焖熟"],
            difficulty=3,
            cook_time_minutes=45,
        )
    )

    assert saved["ok"] is True
    assert any(recipe["name"] == "我家土豆烧肉" for recipe in saved["recipes"])

    shopping = api_server.recipe_shopping(api_server.RecipeShoppingRequest(names=["我家土豆烧肉"]))
    assert shopping["items"]["土豆"] == "2个"
    assert shopping["items"]["五花肉"] == "300g"


def test_custom_recipe_servings_and_shared_ingredients(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    for name, quantity in [("家庭蒸蛋甲", "2个"), ("家庭蒸蛋乙", "3个")]:
        saved = api_server.custom_recipe(api_server.CustomRecipeRequest(
            name=name, ingredients={"鸡蛋": quantity}, steps=["蒸熟"], base_servings=2,
        ))
        assert saved["ok"]
    meals = {meal.name: meal for meal in api_server._custom_recipe_meals()}
    assert meals["家庭蒸蛋甲"].base_servings == 2
    shopping = api_server.recipe_shopping(api_server.RecipeShoppingRequest(names=["家庭蒸蛋甲", "家庭蒸蛋乙"]))
    assert shopping["items"]["鸡蛋"] == "5个"
    with pytest.raises(ValueError):
        api_server.CustomRecipeRequest(name="蒸蛋", base_servings=0)


def test_recipe_servings_are_private_and_resettable(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as first, TestClient(api_server.app) as second:
        first.post("/api/auth/register", json={"email": "servings-a@example.test", "password": "servings-password-a"})
        second.post("/api/auth/register", json={"email": "servings-b@example.test", "password": "servings-password-b"})
        assert first.cookies.get("meal_session") != second.cookies.get("meal_session")
        assert database.get_session_user(first.cookies.get("meal_session"))["id"] != database.get_session_user(second.cookies.get("meal_session"))["id"]
        name = first.get("/api/recipes").json()["recipes"][0]["name"]
        response = first.put("/api/recipes/servings", json={"name": name, "servings": 4})
        assert response.status_code == 200
        find = lambda data: next(r for r in data["recipes"] if r["name"] == name)["base_servings"]
        assert find(response.json()) == 4
        assert find(second.get("/api/recipes").json()) != 4
        assert first.get("/api/account/export").json()["recipe_servings"] == {name: 4}
        assert first.put("/api/recipes/servings", json={"name": name, "servings": 21}).status_code == 422
        assert find(first.put("/api/recipes/servings", json={"name": name, "servings": None}).json()) is None


def test_custom_recipes_with_same_name_keep_account_data_and_tags_isolated(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as first, TestClient(api_server.app) as second:
        first.post("/api/auth/register", json={"email": "custom-a@example.test", "password": "custom-password-a"})
        second.post("/api/auth/register", json={"email": "custom-b@example.test", "password": "custom-password-b"})
        name = "家庭专属菜"
        for client, ingredient, tag in [(first, "鸡蛋", "快手"), (second, "豆腐", "清淡")]:
            response = client.post("/api/recipes/custom", json={
                "name": name, "ingredients": {ingredient: "2个"}, "steps": ["蒸熟"], "tags": [tag],
            })
            assert response.status_code == 200
        for client, ingredient, tag in [(first, "鸡蛋", "快手"), (second, "豆腐", "清淡")]:
            recipe = next(r for r in client.get("/api/recipes").json()["recipes"] if r["name"] == name)
            assert recipe["ingredients"] == {ingredient: "2个"}
            assert recipe["tags"]["style"] == [tag]


def test_custom_recipe_overrides_public_name_after_controller_restart(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={"email": "collision@example.test", "password": "collision-password"})
        name = client.get("/api/recipes").json()["recipes"][0]["name"]
        response = client.post("/api/recipes/custom", json={
            "name": name, "ingredients": {"私人食材": "2个"}, "steps": ["蒸熟"], "base_servings": 3,
        })
        assert response.status_code == 200
        api_server._controllers.clear()
        matches = [r for r in client.get("/api/recipes").json()["recipes"] if r["name"] == name]
        assert len(matches) == 1
        assert matches[0]["ingredients"] == {"私人食材": "2个"}
        assert matches[0]["base_servings"] == 3


def test_generate_endpoint_persists_dish_shape(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    response = api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=120,
            cuisine="家常",
            avoid=[],
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
            dinner_style="清淡",
        )
    )

    prefs = response["artifacts"]["prefs"]
    assert prefs["dish_count"] == 3
    assert prefs["meat_count"] == 1
    assert prefs["vegetable_count"] == 2
    assert "每餐菜数：3 道" in response["artifacts"]["mealPlanMarkdown"]
    assert response["artifacts"]["menu"]
    dinner = response["artifacts"]["menu"][0]["meals"]["dinner"]
    assert isinstance(dinner["timeline"], list)
    assert "parts" in dinner
    optimized = response["artifacts"]["optimizedShoppingList"]
    assert optimized["统计"]["总项目数"] > 0
    categorized_count = sum(
        len(optimized.get(category, []))
        for category in ("蔬菜", "肉蛋奶", "主食", "调料", "水果", "其他")
    )
    assert categorized_count == optimized["统计"]["总项目数"]
    assert optimized["统计"]["预估总价"] > 0
    quality_report = response["artifacts"]["qualityReport"]
    assert quality_report["estimated_cost_by_category"] == optimized["统计"]["分类小计"]
    assert isinstance(quality_report["budget_suggestions"], list)


def test_account_controller_restores_saved_session_after_restart(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    user = database.create_user("restore@example.test", "hashed-password")
    database.save_agent_session(user["id"], {
        "people": 5, "days": 2, "cuisine": "清淡", "avoid": ["香菜"],
    }, ["people", "days", "cuisine", "avoid"])
    token = api_server._active_user_id.set(user["id"])
    try:
        api_server._controllers.clear()
        restored = api_server.controller.state
        assert restored.prefs.people == 5
        assert restored.prefs.days == 2
        assert restored.prefs.cuisine == "清淡"
        assert restored.prefs.avoid == ["香菜"]
        assert restored.confirmed_fields == {"people", "days", "cuisine", "avoid"}
        assert restored.history == []
    finally:
        api_server._active_user_id.reset(token)
def test_replace_endpoint_updates_structured_menu(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=120,
            cuisine="家常",
            avoid=[],
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
        )
    )
    response = api_server.replace_menu_meal(
        api_server.ReplaceMealRequest(day=1, meal_type="dinner", part_type="main")
    )

    assert response["artifacts"]["menu"]
    assert response["artifacts"]["shoppingList"]
    assert "meal_plan.md" in response["reply"] or "output/meal_plan.md" in response["reply"]


def test_reroll_meal_endpoint_keeps_fixed_dishes(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    generated = api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=120,
            cuisine="家常",
            avoid=[],
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
        )
    )
    dinner = generated["artifacts"]["menu"][0]["meals"]["dinner"]
    fixed_dish = dinner["parts"]["main"]
    fixed_key = f"1:dinner:main:{fixed_dish['name']}"

    response = api_server.reroll_menu_meal(
        api_server.RerollMealRequest(day=1, meal_type="dinner", fixed_keys=[fixed_key])
    )

    updated = response["artifacts"]["menu"][0]["meals"]["dinner"]
    assert updated["parts"]["main"]["name"] == fixed_dish["name"]
    assert response["artifacts"]["shoppingList"] is not None


def test_reroll_day_endpoint_updates_menu(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=120,
            cuisine="家常",
            avoid=[],
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
        )
    )
    response = api_server.reroll_menu_day(api_server.RerollDayRequest(day=1, fixed_keys=[]))

    assert response["artifacts"]["menu"]
    assert response["artifacts"]["shoppingList"] is not None
    report = response["artifacts"]["qualityReport"]
    assert report["price_basis"] == "模拟参考价，非实时门店报价"
    assert report["estimated_cost"] >= 0
    if report["estimated_over_budget"]:
        assert report["budget_status"].startswith("模拟估价：预计超出预算")
    elif report["estimated_over_budget"] is False:
        assert report["budget_status"].startswith("模拟估价：预算内")
    else:
        assert report["budget_status"].startswith("估价数据不足")
    assert "重排" in response["reply"]


def test_editing_menu_refreshes_nutrition_warning_and_report(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            cuisine="家常",
            avoid=[],
            health_goal="减脂",
        )
    )
    meal = api_server.controller.current_day_plans[0].breakfast.main
    meal.ingredients["家传香料粉"] = "1勺"

    api_server._persist_current_menu()
    artifacts = api_server._artifacts()
    assessment = artifacts["qualityReport"]["health_goal_assessments"][0]

    assert assessment["status"] == "insufficient_data"
    assert "家传香料粉" in assessment["unknown_ingredients"]
    assert "家传香料粉" in artifacts["nutritionReportMarkdown"]


def test_remove_endpoint_updates_menu_and_shopping(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=120,
            cuisine="家常",
            avoid=[],
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
        )
    )
    dinner_before = api_server._find_mealset(1, "dinner")
    part_type = next(key for key in ("side", "main", "staple", "soup") if getattr(dinner_before, key))
    response = api_server.remove_menu_meal(
        api_server.RemoveMealRequest(day=1, meal_type="dinner", part_type=part_type)
    )

    dinner = response["artifacts"]["menu"][0]["meals"]["dinner"]
    assert dinner["parts"][part_type] is None
    assert response["artifacts"]["shoppingList"] is not None
    assert "已删除" in response["reply"]


def test_remove_extra_endpoint_updates_menu(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    api_server.generate(api_server.GenerateRequest(
        people=2, days=1, budget=120, cuisine="家常", avoid=[], dish_count=5,
        meat_count=2, vegetable_count=3,
    ))
    mealset = api_server._find_mealset(1, "dinner")
    mealset.extras.append(api_server.Meal("测试加菜", {"青菜": "200 克"}, ["清炒"]))
    extra_part = f"extra_{len(mealset.extras)}"
    response = api_server.remove_menu_meal(
        api_server.RemoveMealRequest(day=1, meal_type="dinner", part_type=extra_part)
    )
    assert "测试加菜" not in str(response["artifacts"]["menu"])
    assert "已删除" in response["reply"]


def test_generate_endpoint_excludes_blacklisted_recipe_name(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    blacklisted = api_server.controller.agent.recipe_db[0].name
    response = api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=120,
            cuisine="家常",
            avoid=[],
            blacklist=[blacklisted],
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
        )
    )

    names = []
    for day in response["artifacts"]["menu"]:
        for meal in day["meals"].values():
            for dish in meal["parts"].values():
                if dish:
                    names.append(dish["name"])

    assert blacklisted not in names
    assert blacklisted in response["artifacts"]["prefs"]["avoid"]


def test_generate_endpoint_prioritizes_favorite_recipe(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    favorite = api_server.controller.agent.recipe_db[0].name
    response = api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=120,
            cuisine="家常",
            avoid=[],
            favorites=[favorite],
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
        )
    )

    names = []
    for day in response["artifacts"]["menu"]:
        for meal in day["meals"].values():
            for dish in meal["parts"].values():
                if dish:
                    names.append(dish["name"])

    assert favorite in names
    assert favorite in response["artifacts"]["prefs"]["favorite_recipes"]
    matching = [
        dish
        for day in response["artifacts"]["menu"]
        for meal in day["meals"].values()
        for dish in meal["parts"].values()
        if dish and dish["name"] == favorite
    ]
    assert matching
    assert "你收藏过这道菜" in matching[0]["reasons"]


def test_generate_endpoint_accepts_memory_and_clear_inventory_mode(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    response = api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=100,
            cuisine="家常",
            avoid=[],
            recent_recipes=["西红柿炒蛋"],
            feedback_avoid_recipes=["红烧肉"],
            clear_inventory_mode=True,
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
        )
    )

    prefs = response["artifacts"]["prefs"]
    assert prefs["recent_recipes"] == ["西红柿炒蛋"]
    assert prefs["feedback_avoid_recipes"] == ["红烧肉"]
    assert prefs["clear_inventory_mode"] is True
    assert any("清库存模式" in reason for reason in response["artifacts"]["planReasons"])


def test_pantry_endpoint_adds_and_deletes_items(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    added = api_server.pantry_add(
        api_server.PantryItemRequest(
            name="鸡蛋",
            quantity=6,
            unit="个",
            category="肉蛋奶",
            expiry_date="2026-07-08",
        )
    )
    assert any(item["name"] == "鸡蛋" and item["expiry_date"] == "2026-07-08" for item in added["items"])

    deleted = api_server.pantry_delete(api_server.PantryDeleteRequest(name="鸡蛋"))
    assert all(item["name"] != "鸡蛋" for item in deleted["items"])


def test_pantry_consume_reduces_and_removes_items(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    api_server.pantry_add(
        api_server.PantryItemRequest(
            name="鸡蛋",
            quantity=2,
            unit="个",
            category="肉蛋奶",
        )
    )

    first = api_server.pantry_consume(api_server.PantryConsumeRequest(
        ingredients=[{"name": "鸡蛋", "quantity": 1, "unit": "个"}]))
    egg = next(item for item in first["items"] if item["name"] == "鸡蛋")
    assert egg["quantity"] == 1
    assert first["consumed"] == ["鸡蛋"]

    second = api_server.pantry_consume(api_server.PantryConsumeRequest(
        ingredients=[{"name": "鸡蛋", "quantity": 1, "unit": "个"}]))
    assert all(item["name"] != "鸡蛋" for item in second["items"])


def test_pantry_consume_rejects_mismatched_units_and_excess(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    api_server.pantry_add(api_server.PantryItemRequest(name="鸡肉", quantity=500, unit="g"))
    result = api_server.pantry_consume(api_server.PantryConsumeRequest(ingredients=[
        {"name": "鸡肉", "quantity": 1, "unit": "斤"},
        {"name": "鸡肉", "quantity": 600, "unit": "g"},
    ]))
    assert result["consumed"] == []
    assert result["items"][0]["quantity"] == 500
    result = api_server.pantry_consume(api_server.PantryConsumeRequest(
        ingredients=[{"name": "鸡肉", "quantity": 125.5, "unit": "g"}]))
    assert result["items"][0]["quantity"] == 374.5


def test_artifacts_include_expiring_pantry_items(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    today = api_server.date.today()
    expiry_date = today.isoformat()
    api_server.pantry_add(
        api_server.PantryItemRequest(
            name="豆腐",
            quantity=1,
            unit="盒",
            category="肉蛋奶",
            expiry_date=expiry_date,
        )
    )

    artifacts = api_server._artifacts()
    assert artifacts["expiringPantry"]
    assert artifacts["expiringPantry"][0]["name"] == "豆腐"
    assert artifacts["expiringPantry"][0]["days_left"] == 0
    assert artifacts["expiringPantry"][0]["status"] == "soon"


def test_register_hashes_password_and_keeps_profile_per_account(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    with TestClient(api_server.app) as client:
        response = client.post("/api/auth/register", json={
            "email": " Person@Example.test ", "password": "a-long-test-password",
        })
        result = response.json()
        user = database.find_user_by_email("person@example.test")

        assert response.status_code == 200
        assert result["user"]["email"] == "person@example.test"
        assert user["password_hash"] != "a-long-test-password"
        assert api_server._verify_password("a-long-test-password", user["password_hash"])
        assert "meal_session" in response.headers["set-cookie"]
        duplicate = client.post("/api/auth/register", json={
            "email": "person@example.test", "password": "a-long-test-password",
        })
        assert duplicate.status_code == 409

    database.save_profile(result["user"]["id"], {"account": {"display_name": "厨房A"}})
    second = database.create_user("second@example.test", api_server._hash_password("another-long-password"))
    assert database.read_profile(result["user"]["id"])["account"]["display_name"] == "厨房A"
    assert database.read_profile(second["id"]) == {}


def test_profile_payload_is_bounded_without_overwriting_saved_profile(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={
            "email": "profile-limit@example.test", "password": "profile-limit-password",
        })
        assert client.put("/api/profile", json={"profile": {"tasteProfile": {"style": "清淡"}}}).status_code == 200

        response = client.put("/api/profile", json={"profile": {"history": "x" * (1024 * 1024)}})

        assert response.status_code == 413
        invalid_text = client.put(
            "/api/profile",
            content=b'{"profile":{"name":"\\ud800"}}',
            headers={"Content-Type": "application/json"},
        )
        assert invalid_text.status_code == 422
        assert client.get("/api/profile").json()["profile"] == {"tasteProfile": {"style": "清淡"}}


def test_registration_is_rate_limited_per_ip(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        for index in range(10):
            response = client.post("/api/auth/register", json={
                "email": f"new-user-{index}@example.test",
                "password": "registration-password",
            })
            assert response.status_code == 200
        limited = client.post("/api/auth/register", json={
            "email": "eleventh-user@example.test",
            "password": "registration-password",
        })
        assert limited.status_code == 429


def test_login_throttles_repeated_failures_and_resets_on_success(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={"email": "throttle@example.test", "password": "correct-long-password"})
        for _ in range(4):
            assert client.post("/api/auth/login", json={"email": "throttle@example.test", "password": "wrong"}).status_code == 401
        assert client.post("/api/auth/login", json={"email": "throttle@example.test", "password": "correct-long-password"}).status_code == 200
        for _ in range(5):
            client.post("/api/auth/login", json={"email": "throttle@example.test", "password": "wrong"})
        locked = client.post("/api/auth/login", json={"email": "throttle@example.test", "password": "correct-long-password"})
        assert locked.status_code == 429


def test_login_ip_throttle_cannot_be_bypassed_by_changing_email(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={
            "email": "real-account@example.test", "password": "correct-long-password",
        })
        for index in range(5):
            response = client.post("/api/auth/login", json={
                "email": f"guess-{index}@example.test", "password": "wrong-password",
            })
            assert response.status_code == 401
        locked = client.post("/api/auth/login", json={
            "email": "real-account@example.test", "password": "correct-long-password",
        })
        assert locked.status_code == 429


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": "long-enough-password"},
        {"email": "valid@example.test", "password": "x" * 1025},
    ],
)
def test_registration_rejects_malformed_email_and_oversized_password(tmp_path, monkeypatch, payload):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 422


def test_model_choice_is_available_only_for_server_configured_provider(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    monkeypatch.setenv("QWEN_API_KEY", "test-key")
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={"email": "model@example.test", "password": "model-setting-password"})
        settings = client.get("/api/settings/models").json()
        assert settings["providers"][0]["id"] == "qwen"
        assert "test-key" not in str(settings)
        assert client.put("/api/settings/models", json={"provider": "qwen"}).status_code == 200
        client.put("/api/profile", json={"profile": {"tasteProfile": {"weekday_dinner": "清淡"}}})
        assert client.get("/api/settings/models").json()["selected"] == "qwen"
        assert client.put("/api/settings/models", json={"provider": "not-configured"}).status_code == 422


def test_new_account_defaults_to_only_available_compatible_model(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    monkeypatch.setattr(api_server.llm_qwen, "_read_windows_env_key", lambda _names: None)
    monkeypatch.setattr(api_server.llm_qwen, "_read_dotenv_key", lambda _names: None)
    for name in (
        "QWEN_API_KEY", "AI_API_KEY", "AI_BASE_URL", "AI_MODEL",
        "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL",
        "SILICONFLOW_API_KEY", "SILICONFLOW_BASE_URL", "SILICONFLOW_MODEL",
        "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AI_PROVIDER", "qwen")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-secret")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://deepseek.example.test/v1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-model")

    def effective_client():
        client = api_server.llm_qwen.get_qwen_client()
        return {"client": type(client).__name__, "model": client.model}

    api_server.app.add_api_route("/api/test-default-model", effective_client, methods=["GET"])
    try:
        with TestClient(api_server.app) as client:
            client.post("/api/auth/register", json={
                "email": "default-model@example.test", "password": "default-model-password",
            })
            settings = client.get("/api/settings/models").json()
            assert settings["selected"] == "deepseek"
            assert settings["providers"] == [{
                "id": "deepseek", "name": "DeepSeek", "model": "deepseek-model",
            }]
            assert "deepseek-secret" not in str(settings)
            assert client.get("/api/test-default-model").json() == {
                "client": "OpenAICompatibleClient", "model": "deepseek-model",
            }
    finally:
        api_server.app.router.routes[:] = [
            route for route in api_server.app.router.routes
            if getattr(route, "path", None) != "/api/test-default-model"
        ]


def test_model_provider_is_applied_per_authenticated_http_request(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    monkeypatch.setenv("AI_PROVIDER", "qwen")
    monkeypatch.setenv("QWEN_API_KEY", "qwen-test-key")
    monkeypatch.setenv("AI_API_KEY", "compatible-test-key")
    monkeypatch.setenv("AI_BASE_URL", "https://model.example.test/v1")
    monkeypatch.setenv("AI_MODEL", "compatible-model")

    def effective_client():
        return {"client": type(api_server.llm_qwen.get_qwen_client()).__name__}

    api_server.app.add_api_route("/api/test-effective-model", effective_client, methods=["GET"])
    try:
        with TestClient(api_server.app) as qwen_user, TestClient(api_server.app) as compat_user:
            qwen_user.post("/api/auth/register", json={"email": "qwen-user@example.test", "password": "qwen-account-password"})
            compat_user.post("/api/auth/register", json={"email": "compat-user@example.test", "password": "compat-account-password"})
            assert qwen_user.put("/api/settings/models", json={"provider": "qwen"}).status_code == 200
            assert compat_user.put("/api/settings/models", json={"provider": "openai-compatible"}).status_code == 200
            assert qwen_user.get("/api/test-effective-model").json()["client"] == "QwenClient"
            assert compat_user.get("/api/test-effective-model").json()["client"] == "OpenAICompatibleClient"
            assert qwen_user.get("/api/test-effective-model").json()["client"] == "QwenClient"
    finally:
        api_server.app.router.routes[:] = [
            route for route in api_server.app.router.routes
            if getattr(route, "path", None) != "/api/test-effective-model"
        ]


def test_independent_compatible_models_are_isolated_per_account(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    monkeypatch.setattr(api_server.llm_qwen, "_read_windows_env_key", lambda _names: None)
    monkeypatch.setattr(api_server.llm_qwen, "_read_dotenv_key", lambda _names: None)
    for name in (
        "QWEN_API_KEY", "AI_API_KEY", "AI_BASE_URL", "AI_MODEL",
        "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL",
        "SILICONFLOW_API_KEY", "SILICONFLOW_BASE_URL", "SILICONFLOW_MODEL",
        "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AI_PROVIDER", "qwen")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-secret")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://deepseek.example.test/v1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-model")
    monkeypatch.setenv("SILICONFLOW_API_KEY", "silicon-secret")
    monkeypatch.setenv("SILICONFLOW_BASE_URL", "https://silicon.example.test/v1")
    monkeypatch.setenv("SILICONFLOW_MODEL", "silicon-model")

    def effective_client():
        client = api_server.llm_qwen.get_qwen_client()
        return {"model": client.model, "base_url": getattr(client, "base_url", "")}

    api_server.app.add_api_route("/api/test-account-model", effective_client, methods=["GET"])
    try:
        with TestClient(api_server.app) as deepseek_user, TestClient(api_server.app) as silicon_user:
            deepseek_user.post("/api/auth/register", json={
                "email": "deepseek-user@example.test", "password": "deepseek-account-password",
            })
            silicon_user.post("/api/auth/register", json={
                "email": "silicon-user@example.test", "password": "silicon-account-password",
            })
            assert deepseek_user.put("/api/settings/models", json={"provider": "deepseek"}).status_code == 200
            assert silicon_user.put("/api/settings/models", json={"provider": "siliconflow"}).status_code == 200
            assert deepseek_user.get("/api/test-account-model").json() == {
                "model": "deepseek-model", "base_url": "https://deepseek.example.test/v1/chat/completions",
            }
            assert silicon_user.get("/api/test-account-model").json() == {
                "model": "silicon-model", "base_url": "https://silicon.example.test/v1/chat/completions",
            }
            assert deepseek_user.get("/api/test-account-model").json()["model"] == "deepseek-model"
    finally:
        api_server.app.router.routes[:] = [
            route for route in api_server.app.router.routes
            if getattr(route, "path", None) != "/api/test-account-model"
        ]


def test_change_password_rotates_all_account_sessions(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as owner, TestClient(api_server.app) as old_session:
        credentials = {"email": "password@example.test", "password": "old-long-password"}
        owner.post("/api/auth/register", json=credentials)
        old_session.post("/api/auth/login", json=credentials)
        rejected = owner.post("/api/auth/change-password", json={
            "current_password": "wrong-password", "new_password": "new-long-password"
        })
        assert rejected.status_code == 400
        changed = owner.post("/api/auth/change-password", json={
            "current_password": "old-long-password", "new_password": "new-long-password"
        })
        assert changed.status_code == 200
        assert owner.get("/api/auth/me").status_code == 200
        assert old_session.get("/api/auth/me").status_code == 401
        owner.post("/api/auth/logout")
        assert owner.post("/api/auth/login", json={
            "email": "password@example.test", "password": "new-long-password"
        }).status_code == 200


def test_logout_discards_in_memory_chat_history_but_restores_saved_preferences(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        assert client.post("/api/auth/register", json={
            "email": "logout-memory@example.test", "password": "logout-memory-password",
        }).status_code == 200
        assert client.get("/api/state").status_code == 200
        user = database.get_session_user(client.cookies.get("meal_session"))
        first_controller = api_server._controllers[user["id"]]
        first_controller.state.history = [
            {"role": "user", "content": "只留在内存的聊天内容"},
            {"role": "assistant", "content": "临时回复"},
        ]
        first_controller.state.prefs.people = 4
        database.save_agent_session(
            user["id"], vars(first_controller.state.prefs), list(first_controller.state.confirmed_fields),
        )

        assert client.post("/api/auth/logout").status_code == 200
        assert user["id"] not in api_server._controllers
        assert client.post("/api/auth/login", json={
            "email": "logout-memory@example.test", "password": "logout-memory-password",
        }).status_code == 200
        assert client.get("/api/state").status_code == 200

        restored = api_server._controllers[user["id"]]
        assert restored is not first_controller
        assert restored.state.history == []
        assert restored.state.prefs.people == 4


def test_http_auth_and_pantry_are_isolated_between_accounts(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as first, TestClient(api_server.app) as second:
        assert first.get("/api/pantry").status_code == 401
        assert first.post(
            "/api/auth/register",
            json={"email": "first@example.test", "password": "first-secure-password"},
        ).status_code == 200
        assert first.post(
            "/api/pantry",
            json={"name": "只属于甲的豆腐", "quantity": 2, "unit": "盒", "category": "肉蛋奶"},
        ).status_code == 200

        assert second.post(
            "/api/auth/register",
            json={"email": "second@example.test", "password": "second-secure-password"},
        ).status_code == 200
        assert second.get("/api/pantry").json()["items"] == []
        assert first.get("/api/pantry").json()["items"][0]["name"] == "只属于甲的豆腐"


def test_delete_account_removes_owned_data_and_files_only(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as owner, TestClient(api_server.app) as other:
        owner.post("/api/auth/register", json={
            "email": "delete-me@example.test", "password": "delete-account-password",
        })
        other.post("/api/auth/register", json={
            "email": "keep-me@example.test", "password": "keep-account-password",
        })
        owner_id = database.get_session_user(owner.cookies.get("meal_session"))["id"]
        other_id = database.get_session_user(other.cookies.get("meal_session"))["id"]
        owner.post("/api/pantry", json={
            "name": "仅删除用户的食材", "quantity": 1, "unit": "份", "category": "其他",
        })
        other.post("/api/pantry", json={
            "name": "保留用户的食材", "quantity": 1, "unit": "份", "category": "其他",
        })
        owner.post("/api/recipes/custom", json={
            "name": "删除用户的菜", "ingredients": {"豆腐": "1盒"}, "steps": ["炖煮"],
        })
        database.add_menu_history(owner_id, "待删除菜单", {"menu": []})
        database.add_recipe_feedback(owner_id, "待删除菜", "like")
        owner_output = api_server.OUTPUT_DIR / f"user_{owner_id}"
        other_output = api_server.OUTPUT_DIR / f"user_{other_id}"
        owner_custom_data = api_server.DATA_DIR / f"user_{owner_id}"
        owner_output.mkdir(parents=True)
        owner_custom_data.mkdir(parents=True, exist_ok=True)
        (owner_output / "meal_plan.md").write_text("个人菜单", encoding="utf-8")

        deleted = owner.delete("/api/account")

        assert deleted.status_code == 200
        assert owner.get("/api/auth/me").status_code == 401
        assert not owner_output.exists()
        assert not owner_custom_data.exists()
        assert database.get_session_user(owner.cookies.get("meal_session", "")) is None
        assert database.list_pantry(owner_id) == []
        assert database.list_menu_history(owner_id) == []
        assert database.recipe_feedback_preferences(owner_id) == {"favorites": [], "avoid": []}
        assert other.get("/api/pantry").json()["items"][0]["name"] == "保留用户的食材"


def test_delete_account_reports_file_cleanup_failure_and_keeps_database_account(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={
            "email": "retry-delete@example.test", "password": "retry-delete-password",
        })
        user = database.get_session_user(client.cookies.get("meal_session"))
        remove_tree = api_server.shutil.rmtree

        def fail_cleanup(_path):
            raise PermissionError("simulated filesystem denial")

        monkeypatch.setattr(api_server.shutil, "rmtree", fail_cleanup)
        response = client.delete("/api/account")
        assert response.status_code == 500
        assert "账号记录已保留" in response.json()["detail"]
        assert client.get("/api/auth/me").status_code == 401
        assert database.find_user_by_email("retry-delete@example.test")["id"] == user["id"]

        monkeypatch.setattr(api_server.shutil, "rmtree", remove_tree)
        login = client.post("/api/auth/login", json={
            "email": "retry-delete@example.test", "password": "retry-delete-password",
        })
        assert login.status_code == 200
        retry = client.delete("/api/account")
        assert retry.status_code == 200
        assert database.find_user_by_email("retry-delete@example.test") is None


def test_authenticated_mutation_rejects_untrusted_browser_origin(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        client.post(
            "/api/auth/register",
            json={"email": "origin@example.test", "password": "origin-secure-password"},
        )
        response = client.post(
            "/api/pantry",
            headers={"Origin": "https://attacker.invalid"},
            json={"name": "不应写入", "quantity": 1, "unit": "份", "category": "其他"},
        )
    assert response.status_code == 403
    assert response.json()["detail"] == "请求来源不受信任"


def test_all_private_api_routes_require_authentication(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    public_routes = {
        ("GET", "/api/health"),
        ("POST", "/api/auth/register"),
        ("POST", "/api/auth/login"),
        ("POST", "/api/auth/logout"),
    }
    private_routes = [
        (method, route.path)
        for route in api_server.app.routes
        if (path := getattr(route, "path", "")).startswith("/api/")
        for method in (getattr(route, "methods", set()) or set())
        if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}
        and (method, path) not in public_routes
    ]
    assert private_routes

    with TestClient(api_server.app) as client:
        for method, path in private_routes:
            response = client.request(method, path, json={} if method != "GET" else None)
            assert response.status_code == 401, f"{method} {path} should require login"


@pytest.mark.parametrize("path", ["/api/auth/register", "/api/auth/login"])
def test_public_auth_mutations_reject_untrusted_browser_origin(tmp_path, monkeypatch, path):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        response = client.post(
            path,
            headers={"Origin": "https://attacker.invalid"},
            json={"email": "csrf@example.test", "password": "long-password-value"},
        )
    assert response.status_code == 403


def test_generate_rejects_invalid_today_status_at_request_boundary(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={
            "email": "today-status@example.test", "password": "today-status-password",
        })
        response = client.post("/api/generate", json={
            "people": 2,
            "days": 1,
            "today_status": {"energy": "exhausted", "time_limit": "not-a-number", "appetite": "light"},
        })
    assert response.status_code == 422


def test_menu_history_and_feedback_are_persisted_per_account(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as first, TestClient(api_server.app) as second:
        first.post("/api/auth/register", json={"email": "history-a@example.test", "password": "history-password-a"})
        second.post("/api/auth/register", json={"email": "history-b@example.test", "password": "history-password-b"})
        first_user = database.get_session_user(first.cookies.get("meal_session"))
        database.add_menu_history(first_user["id"], "一日菜单", {"menu": [{"title": "晚餐"}]})
        database.add_agent_run(first_user["id"], "menu_generation", [{"node": "quality_check", "status": "ok", "duration_ms": 1}])

        assert first.get("/api/menu/history").json()["items"][0]["title"] == "一日菜单"
        assert second.get("/api/menu/history").json()["items"] == []
        assert first.get("/api/agent/runs").json()["items"][0]["trace"][0]["node"] == "quality_check"
        assert second.get("/api/agent/runs").json()["items"] == []
        assert first.post(
            "/api/recipes/feedback",
            json={"recipe_name": "清炒西兰花", "feedback_type": "like"},
        ).status_code == 200
        assert first.get("/api/recipes/feedback/summary").json()["by_type"] == {"like": 1}
        assert second.get("/api/recipes/feedback/summary").json()["total"] == 0
        first_user = database.get_session_user(first.cookies.get("meal_session"))
        assert database.recipe_feedback_preferences(first_user["id"])["favorites"] == ["清炒西兰花"]
        first.post(
            "/api/recipes/feedback",
            json={"recipe_name": "清炒西兰花", "feedback_type": "trouble"},
        )
        summary = first.get("/api/recipes/feedback/summary").json()
        assert summary["by_type"] == {"like": 1, "trouble": 1}
        assert summary["recent"][0]["feedback_type"] == "trouble"
        assert database.recipe_feedback_preferences(first_user["id"])["avoid"] == ["清炒西兰花"]
        assert second.post(
            "/api/recipes/feedback",
            json={"recipe_name": "清炒西兰花", "feedback_type": "invalid"},
        ).status_code == 422
        created_recipe = first.post("/api/recipes/custom", json={
            "name": "我家的番茄豆腐", "ingredients": {"番茄": "2个", "豆腐": "1盒"},
            "steps": ["切块", "炖煮"], "tags": ["家常"],
        })
        assert created_recipe.status_code == 200
        exported = first.get("/api/account/export").json()
        assert exported["menu_history"][0]["title"] == "一日菜单"
        assert exported["feedback"][0]["recipe_name"] == "清炒西兰花"
        assert exported["custom_recipes"][0]["name"] == "我家的番茄豆腐"
        assert second.get("/api/account/export").json()["custom_recipes"] == []


def test_weather_endpoint_requires_login_and_never_persists_city(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    monkeypatch.setattr(api_server, "get_current_weather", lambda city: {
        "city": city, "temperature_c": 8, "category": "rain", "condition": "有雨",
    })
    with TestClient(api_server.app) as client:
        assert client.post("/api/context/weather", json={"city": "杭州"}).status_code == 401
        client.post("/api/auth/register", json={"email": "weather@example.test", "password": "weather-password"})
        result = client.post("/api/context/weather", json={"city": "杭州"})
        assert result.status_code == 200
        assert result.json()["category"] == "rain"
        profile = client.get("/api/profile").json()["profile"]
        assert "杭州" not in str(profile)


def test_mock_environment_endpoint_is_authenticated_and_not_persisted(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    sample = {
        "temperature_c": 28.0, "humidity_percent": 72.0,
        "air_quality": "moderate", "source": "mock",
    }
    monkeypatch.setattr(api_server, "get_mock_environment", lambda: sample)
    with TestClient(api_server.app) as client:
        assert client.post("/api/context/environment/mock").status_code == 401
        client.post("/api/auth/register", json={
            "email": "environment@example.test", "password": "environment-password",
        })
        response = client.post("/api/context/environment/mock")
        assert response.status_code == 200
        assert response.json() == sample
        assert "environment" not in client.get("/api/profile").json()["profile"]
        assert api_server.GenerateRequest(today_status={"environment": sample}).today_status.environment.source == "mock"
        api_server._default_controller.state.prefs.today_status = {
            "energy": "normal", "time_limit": 45, "appetite": "any", "environment": sample,
        }
        reasons = api_server._plan_reasons()
        assert any("本次模拟环境上下文" in reason for reason in reasons)
        assert not any("28.0" in reason or "72.0" in reason for reason in reasons)
        invalid = client.post("/api/generate", json={
            "today_status": {"environment": {**sample, "humidity_percent": 101}},
        })
        assert invalid.status_code == 422


def test_chat_routes_explicit_recipe_question_to_local_recipe_details(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        assert client.post("/api/auth/register", json={
            "email": "recipe-question@example.test", "password": "recipe-question-password",
        }).status_code == 200
        recipe = client.get("/api/recipes").json()["recipes"][0]
        response = client.post("/api/chat", json={"message": f"{recipe['name']}怎么做？"})
        assert response.status_code == 200
        assert recipe["name"] in response.json()["reply"]
        assert "食材" in response.json()["reply"]
        assert "做法" in response.json()["reply"]
        assert response.json()["artifacts"]["modelUsage"]["source"] == "none"


def test_chat_exposes_aggregated_provider_usage_without_prompt_content(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":10,"completion_tokens":2,"total_tokens":12}}'

    monkeypatch.setattr(api_server.llm_qwen.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    monkeypatch.setenv("MODEL_REQUEST_TOKEN_BUDGET", "512")
    client_model = api_server.llm_qwen.OpenAICompatibleClient("secret", "model", "https://provider.test/chat/completions")
    monkeypatch.setattr(api_server.AgentController, "_handle_user_message", lambda _self, text: client_model.generate(text))
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={"email": "usage@example.test", "password": "usage-password"})
        result = client.post("/api/chat", json={"message": "private question"}).json()
        usage = result["artifacts"]["modelUsage"]
        assert usage == {
                "calls": 1, "input_tokens": 10, "output_tokens": 2, "total_tokens": 12,
                "models": ["model"], "providers": ["provider.test"], "source": "provider",
            "budget_tokens": 512, "budget_exceeded": False,
            "elapsed_seconds": usage["elapsed_seconds"], "time_budget_seconds": 120.0,
            "time_budget_exceeded": False,
        }
        assert "private question" not in str(usage)


def test_latest_negative_feedback_overrides_stale_favorite_during_generation(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    with TestClient(api_server.app) as client:
        assert client.post("/api/auth/register", json={
            "email": "feedback-priority@example.test", "password": "feedback-priority-password",
        }).status_code == 200
        recipe_name = client.get("/api/recipes").json()["recipes"][0]["name"]
        assert client.post("/api/recipes/feedback", json={
            "recipe_name": recipe_name, "feedback_type": "like",
        }).status_code == 200
        assert client.post("/api/recipes/feedback", json={
            "recipe_name": recipe_name, "feedback_type": "dislike",
        }).status_code == 200

        response = client.post("/api/generate", json={
            "people": 2,
            "days": 1,
            "favorites": [recipe_name],
        })

    assert response.status_code == 200
    prefs = response.json()["artifacts"]["prefs"]
    assert recipe_name not in (prefs["favorite_recipes"] or [])
    assert recipe_name in prefs["feedback_avoid_recipes"]


def test_generate_uses_recent_eaten_feedback_from_current_account(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)
    captured = {}

    def fake_generate(self, pantry_data=None):
        captured["recent"] = self.state.prefs.recent_recipes
        return "done"

    monkeypatch.setattr(api_server.AgentController, "generate", fake_generate)
    with TestClient(api_server.app) as client:
        client.post("/api/auth/register", json={
            "email": "recent-eaten@example.test", "password": "recent-eaten-password",
        })
        assert client.post("/api/recipes/feedback", json={
            "recipe_name": "清蒸鱼", "feedback_type": "ate",
        }).status_code == 200
        assert client.post("/api/recipes/feedback", json={
            "recipe_name": "红烧肉", "feedback_type": "skipped",
        }).status_code == 200
        request = client.post("/api/generate", json={
            "people": 2, "days": 1, "recent_recipes": ["过期的本地旧记录"],
        })
    assert request.status_code == 200
    assert captured["recent"] == ["清蒸鱼"]


def test_failed_menu_generation_persists_only_safe_trace_for_owner(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    def fail_with_trace(self, pantry_data=None):
        self.agent.last_execution_trace = [{
            "node": "quality_check", "status": "error", "duration_ms": 4.2,
            "error_type": "ValueError", "error_message": "private recipe and preferences",
        }]
        raise ValueError("private recipe and preferences")

    monkeypatch.setattr(api_server.AgentController, "generate", fail_with_trace)
    with TestClient(api_server.app, raise_server_exceptions=False) as client:
        client.post("/api/auth/register", json={
            "email": "failed-run@example.test", "password": "failed-run-password",
        })
        user = database.get_session_user(client.cookies.get("meal_session"))
        response = client.post("/api/generate", json={"people": 2, "days": 1})
        assert response.status_code == 500
        first = database.list_agent_runs(user["id"])
        assert first[0]["run_type"] == "menu_generation_failed"
        assert first[0]["trace"] == [{
            "node": "quality_check", "status": "error", "duration_ms": 4.2,
            "error_type": "ValueError",
        }]
        assert "private recipe" not in str(first)


def test_generate_deducts_pantry_items_from_shopping_list(tmp_path, monkeypatch):
    _isolate_outputs(tmp_path, monkeypatch)

    api_server.pantry_add(
        api_server.PantryItemRequest(name="鸡蛋", quantity=6, unit="个", category="肉蛋奶")
    )
    response = api_server.generate(
        api_server.GenerateRequest(
            people=2,
            days=1,
            budget=120,
            cuisine="家常",
            avoid=[],
            favorites=["西红柿炒蛋"],
            dish_count=3,
            meat_count=1,
            vegetable_count=2,
        )
    )

    shopping = response["artifacts"]["shoppingList"]["items"]
    # 无基准份量的菜谱不能证明现有库存足够。
    assert "鸡蛋" not in shopping or shopping["鸡蛋"].startswith("数据不足")
