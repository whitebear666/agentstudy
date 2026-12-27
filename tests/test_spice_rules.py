import pytest

from scripts.tag_recipes import infer_tags
from skills.recipe_quality import clean_recipe_object, infer_spice


@pytest.mark.parametrize("name,ingredients,expected", [
    ("水煮玉米", {"玉米": "1根"}, "none"),
    ("水煮蛋", {"鸡蛋": "2个"}, "none"),
    ("椒盐玉米", {"玉米": "1根", "椒盐": "适量"}, "none"),
    ("黑椒牛柳", {"牛肉": "200g", "黑胡椒": "适量"}, "none"),
    ("青椒土豆丝", {"青椒": "1个", "土豆": "1个"}, "unknown"),
    ("水煮肉片", {"猪肉": "200g", "干辣椒": "适量"}, "medium"),
    ("清蒸鱼", {"鱼": "1条", "辣椒": "适量"}, "medium"),
])
def test_spice_rules_use_ingredient_evidence(name, ingredients, expected):
    assert infer_spice(name, ingredients, []) == expected
    assert infer_tags(name, ingredients, ["做熟"])['spicy'] == expected
    source = {"name": name, "ingredients": ingredients, "steps": ["做熟"], "tags": {"spicy": "medium"}}
    assert clean_recipe_object(source)["tags"]["spicy"] == expected


def test_known_hot_label_is_not_downgraded_by_chili_ingredient():
    assert infer_spice("炒肉", {"干辣椒": "适量"}, [], "hot") == "hot"
