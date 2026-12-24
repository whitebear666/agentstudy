from __future__ import annotations


from skills.shopping_list_optimizer import ShoppingListOptimizer
from skills.price_fetcher import PriceFetcher
from skills.ingredient_normalizer import normalize_shopping


def test_normalizes_aliases_merges_quantities_and_filters_noise():
    result = normalize_shopping({
        "盐": "2g", "食用盐": "3g", "精盐": "1g", "水": "500ml",
        "炒锅": "1个", "https://example.test/photo.jpg": "1份", "西红柿": "2个", "番茄": "1个",
    })

    assert result == {"盐": "6g", "西红柿": "3个"}


def test_unknown_units_remain_visible_when_aliases_merge():
    assert normalize_shopping({"盐": "少许", "食盐": "适量"}) == {"盐": "少许 + 适量"}


def test_optimizer_keeps_categories_and_estimates_mixed_units(tmp_path, monkeypatch):
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(tmp_path / "price_cache.json"))
    optimizer = ShoppingListOptimizer()

    result = optimizer.optimize({
        "西红柿": "2个",
        "鸡胸肉": "300g",
        "盐": "少许",
        "家庭自制食材": "1份",
    }, budget=20)

    assert result["蔬菜"][0]["name"] == "西红柿"
    assert result["蔬菜"][0]["estimated_price"] == 3.0
    assert result["肉蛋奶"][0]["estimated_price"] == 13.2
    assert result["调料"][0]["estimated_price"] == 0.3
    assert result["其他"][0]["name"] == "家庭自制食材"
    assert result["统计"]["总项目数"] == 4
    assert result["统计"]["预估总价"] == 21.5
    assert sum(result["统计"]["分类小计"].values()) == 21.5
    assert result["统计"]["是否超支"] is None
    assert result["统计"]["未知项目数"] == 3
    assert "按每个约150克换算" in optimizer.to_markdown(result)


def test_budget_distinguishes_complete_unknown_and_proven_overrun(tmp_path, monkeypatch):
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(tmp_path / "prices.json"))
    optimizer = ShoppingListOptimizer()
    assert optimizer.optimize({"鸡蛋": "2个"}, 5)["统计"]["是否超支"] is False
    partial = {"鸡蛋": "2个", "盐": "适量"}
    assert optimizer.optimize(partial, 5)["统计"]["是否超支"] is None
    assert optimizer.optimize(partial, 1)["统计"]["是否超支"] is True


def test_read_only_price_estimation_does_not_touch_cache(tmp_path, monkeypatch):
    cache = tmp_path / "prices.json"
    cache.write_text("original", encoding="utf-8")
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(cache))
    optimizer = ShoppingListOptimizer(PriceFetcher(use_cache=False, persist_cache=False))
    optimizer.optimize({"鸡蛋": "2个"}, 10)
    assert cache.read_text(encoding="utf-8") == "original"


def test_unclassified_ingredients_are_not_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(tmp_path / "price_cache.json"))
    optimizer = ShoppingListOptimizer()

    result = optimizer.optimize({"家传食材": "1份"})

    assert result["其他"][0]["name"] == "家传食材"


def test_replacement_estimate_uses_same_recipe_quantity(tmp_path, monkeypatch):
    monkeypatch.setattr(PriceFetcher, "CACHE_FILE", str(tmp_path / "price_cache.json"))
    optimizer = ShoppingListOptimizer()

    assert optimizer.estimate_cost("鸡肉", 100, "g") == 3.6
    assert optimizer.estimate_cost("鸡肉", 500, "g") == 18.0
