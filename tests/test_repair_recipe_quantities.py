import zipfile

from scripts.import_howtocook import (explicit_batch_ingredients, explicit_single_serving_batch,
                                      explicit_complete_batch, merge_complete_batch)
from scripts.repair_recipe_quantities import repair_quantities


def test_batch_quantities_require_explicit_complete_list():
    source = "# 蒸蛋\n## 计算\n一份够 2 人吃。\n每份：\n- 鸡蛋 2个\n- 盐 3g\n## 操作\n1. 蒸熟\n"
    assert explicit_batch_ingredients(source) == {"鸡蛋": "2个", "盐": "3g"}
    assert explicit_batch_ingredients(source.replace("盐 3g", "盐适量")) == {}
    assert explicit_batch_ingredients(source.replace("盐 3g", "盐 3g（可选）")) == {}
    assert explicit_batch_ingredients(source.replace("每份：", "总量：")) == {}
    assert explicit_batch_ingredients(source.replace("2 人", "2-3 人")) == {}


def test_repair_quantities_preserves_existing_and_is_idempotent(tmp_path):
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("repo/dishes/test.md", "# 蒸蛋\n## 计算\n一份够 2 人吃。\n每份：\n- 鸡蛋 2个\n## 操作\n1. 蒸熟\n")
    recipes = [{"name": "蒸蛋", "ingredients": {"鸡蛋": "适量"}, "tags": {"style": "家常"}}]
    assert repair_quantities(recipes, archive) == ["蒸蛋"]
    assert recipes[0]["base_servings"] == 2
    assert recipes[0]["ingredients"] == {"鸡蛋": "2个"}
    assert recipes[0]["tags"] == {"style": "家常"}
    assert repair_quantities(recipes, archive) == []
def test_single_serving_batch_is_only_a_partial_candidate():
    text = "# 蒸蛋的做法\n## 计算\n2 人食用\n- 鸡蛋 2个\n- 盐适量\n- 水 100ml\n## 操作\n1. 蒸熟"
    assert explicit_single_serving_batch(text) == (2, {"鸡蛋": "2个", "水": "100ml"})
    assert explicit_single_serving_batch(text.replace("2 人食用", "2-3 人食用")) is None
    assert explicit_single_serving_batch(text.replace("2 人食用", "按需调整")) is None


def test_complete_batch_requires_every_line_and_exact_ingredient_coverage(tmp_path):
    source = "# 蒸蛋\n## 计算\n2 人食用版本\n- 鸡蛋 2个\n- 盐 3g\n## 操作\n1. 蒸熟\n"
    assert explicit_complete_batch(source) == (2, {"鸡蛋": "2个", "盐": "3g"})
    assert explicit_complete_batch(source.replace("3g", "适量")) is None
    assert explicit_complete_batch(source.replace("2 人", "2-3 人")) is None
    assert explicit_complete_batch(source.replace("3g", "3g（可选）")) is None
    assert explicit_complete_batch(source.replace("蒸熟", "加入 10ml - 15ml 油")) is None
    assert merge_complete_batch({"鸡蛋": "适量"}, {"鸡蛋": "2个", "盐": "3g"}) is None
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("repo/dishes/a.md", source)
    recipes = [{"name": "蒸蛋", "ingredients": {"鸡蛋": "适量", "盐": "适量"}, "steps": ["蒸熟"]}]
    assert repair_quantities(recipes, archive) == ["蒸蛋"]
    assert recipes[0]["base_servings"] == 2


def test_partial_quantities_preserve_unknowns_and_duplicates_are_rejected(tmp_path):
    archive = tmp_path / "source.zip"
    source = "# 蒸蛋的做法\n## 计算\n2 人食用\n- 鸡蛋 2个\n- 盐适量\n## 操作\n1. 蒸熟\n"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("repo/dishes/a.md", source)
    recipes = [{"name": "蒸蛋的做法", "ingredients": {"鸡蛋": "适量", "盐": "适量"}, "steps": ["蒸熟"]}]
    variant = [{**recipes[0], "steps": ["煮熟"]}]
    assert repair_quantities(variant, archive) == []
    candidates = []
    assert repair_quantities(recipes, archive, candidates=candidates) == ["蒸蛋的做法"]
    assert recipes[0]["base_servings_source"] == "source_partial"
    assert recipes[0]["ingredients"] == {"鸡蛋": "2个", "盐": "适量"}
    with zipfile.ZipFile(archive, "a") as zipped:
        zipped.writestr("repo/dishes/b.md", source)
    candidates.clear()
    assert repair_quantities(recipes, archive, candidates=candidates) == []
    assert candidates == []
