from scripts.import_howtocook import explicit_servings, parse_recipe_md


def test_only_unambiguous_declared_servings_are_extracted(tmp_path):
    assert explicit_servings("- 食用人数：2人") == 2
    assert explicit_servings("份数：3份\n适合人数：2人") is None
    assert explicit_servings("食用人数：2-3人") is None
    assert explicit_servings("适合人数：2人\n份数：2-3份") is None
    assert explicit_servings("鸡蛋2个，可供2人食用") is None
    assert explicit_servings("份数：99份") is None
    assert explicit_servings("一份正好够 2-3 个人吃。") is None
    assert explicit_servings("一份够 2 个人吃。") == 2
    assert explicit_servings("一份约可供 3 人食用。") == 3
    assert explicit_servings("一份够 2 人吃。\n食用人数：3人") is None
    assert explicit_servings("一份够 2 人吃。\n如果只有 1 人食用，可以减半。") == 2

    path = tmp_path / "蒸蛋.md"
    path.write_text("# 蒸蛋\n食用人数：2人\n## 食材\n- 鸡蛋：2个\n## 做法\n1. 蒸熟\n", encoding="utf-8")
    recipe, error = parse_recipe_md(path)
    assert error is None
    assert recipe["base_servings"] == 2
    assert recipe["base_servings_source"] == "source_explicit"


def test_calculation_and_operation_sections_use_actual_quantities_and_steps(tmp_path):
    path = tmp_path / "蒸蛋.md"
    path.write_text("# 蒸蛋\n简介\n## 必备原料和工具\n- 鸡蛋\n- 碗\n## 计算\n一份正好够 2 人吃。\n每份：\n\n- 鸡蛋 2个\n- 水 100ml\n## 操作\n1. 打散鸡蛋\n2. 蒸熟\n## 附加内容\n注意事项\n", encoding="utf-8")
    recipe, error = parse_recipe_md(path)
    assert error is None
    assert recipe["ingredients"] == {"鸡蛋": "2个", "水": "100ml"}
    assert recipe["steps"] == ["打散鸡蛋", "蒸熟"]
    assert recipe["base_servings"] == 2


def test_nested_operation_details_are_kept_without_intro(tmp_path):
    path = tmp_path / "测试.md"
    path.write_text("# 测试\n简介\n## 必备原料和工具\n- 鸡蛋\n## 计算\n一份正好够 2 人吃。\n每份：\n- 鸡蛋 2个\n## 操作\n1. 备菜\n  - 打散鸡蛋\n2. 蒸制\n  - 蒸熟\n## 附加内容\n注意\n", encoding="utf-8")
    recipe, _ = parse_recipe_md(path)
    assert recipe["steps"] == ["备菜；打散鸡蛋", "蒸制；蒸熟"]
