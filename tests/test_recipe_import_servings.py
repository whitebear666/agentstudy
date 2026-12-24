from scripts.import_howtocook import explicit_servings, parse_recipe_md


def test_only_unambiguous_declared_servings_are_extracted(tmp_path):
    assert explicit_servings("- 食用人数：2人") == 2
    assert explicit_servings("份数：3份\n适合人数：2人") is None
    assert explicit_servings("食用人数：2-3人") is None
    assert explicit_servings("适合人数：2人\n份数：2-3份") is None
    assert explicit_servings("鸡蛋2个，可供2人食用") is None
    assert explicit_servings("份数：99份") is None

    path = tmp_path / "蒸蛋.md"
    path.write_text("# 蒸蛋\n食用人数：2人\n## 食材\n- 鸡蛋：2个\n## 做法\n1. 蒸熟\n", encoding="utf-8")
    recipe, error = parse_recipe_md(path)
    assert error is None
    assert recipe["base_servings"] == 2
    assert recipe["base_servings_source"] == "source_explicit"
