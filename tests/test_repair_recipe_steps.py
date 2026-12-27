import zipfile

from scripts.repair_recipe_steps import clean_step_images, repair_steps


def test_repair_only_exact_source_intro_and_preserves_tags(tmp_path):
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("repo/dishes/test.md", "# 蒸蛋\n原始简介\n## 操作\n1. 打蛋\n2. 蒸熟\n")
    recipes = [
        {"name": "蒸蛋", "steps": ["原始简介"], "tags": {"spicy": "none"}},
        {"name": "蒸蛋", "steps": ["人工修改"]},
        {"name": "其他", "steps": ["原始简介"]},
    ]
    assert repair_steps(recipes, archive) == ["蒸蛋"]
    assert recipes[0] == {"name": "蒸蛋", "steps": ["打蛋", "蒸熟"], "tags": {"spicy": "none"}}
    assert recipes[1]["steps"] == ["人工修改"]


def test_clean_step_images_keeps_adjacent_text():
    recipes = [{"steps": ["![图](./a.jpg)", "![图](./a.jpg)；切片", "蒸熟"]}]
    clean_step_images(recipes)
    assert recipes[0]["steps"] == ["切片", "蒸熟"]
