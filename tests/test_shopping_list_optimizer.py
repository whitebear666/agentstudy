from __future__ import annotations


from skills.shopping_list_optimizer import ShoppingListOptimizer


def test_optimizer_keeps_categories_and_estimates_mixed_units(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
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
    assert result["统计"]["是否超支"] is True
    assert "按每个约150克换算" in optimizer.to_markdown(result)


def test_unclassified_ingredients_are_not_dropped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    optimizer = ShoppingListOptimizer()

    result = optimizer.optimize({"家传食材": "1份"})

    assert result["其他"][0]["name"] == "家传食材"


def test_replacement_estimate_uses_same_recipe_quantity(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    optimizer = ShoppingListOptimizer()

    assert optimizer.estimate_cost("鸡肉", 100, "g") == 3.6
    assert optimizer.estimate_cost("鸡肉", 500, "g") == 18.0
