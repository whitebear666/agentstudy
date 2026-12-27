import zipfile

from scripts.import_howtocook import explicit_batch_ingredients, explicit_single_serving_batch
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


def test_partial_candidates_never_modify_recipes_and_duplicates_are_rejected(tmp_path):
    archive = tmp_path / "source.zip"
    source = "# 蒸蛋的做法\n## 计算\n2 人食用\n- 鸡蛋 2个\n- 盐适量\n## 操作\n1. 蒸熟\n"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("repo/dishes/a.md", source)
    recipes = [{"name": "蒸蛋的做法", "ingredients": {"鸡蛋": "适量"}}]
    candidates = []
    assert repair_quantities(recipes, archive, candidates=candidates) == []
    assert candidates[0]["status"] == "needs_review"
    assert "base_servings" not in recipes[0]
    with zipfile.ZipFile(archive, "a") as zipped:
        zipped.writestr("repo/dishes/b.md", source)
    candidates.clear()
    assert repair_quantities(recipes, archive, candidates=candidates) == []
    assert candidates == []
