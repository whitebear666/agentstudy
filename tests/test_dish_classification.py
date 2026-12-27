import pytest

from skills.meal_classifier import MealClassifierSkill


@pytest.mark.parametrize("name,ingredients,tags,protein,vegetable", [
    ("清炒白菜", {"白菜": "300g", "鸡精": "少许"}, {"protein_level": "high"}, False, True),
    ("蒜蓉西兰花", {"西兰花": "300g", "蚝油": "1勺"}, {}, False, True),
    ("鱼香茄子", {"茄子": "1个", "豆瓣酱": "少许"}, {}, False, True),
    ("番茄炒蛋", {"鸡蛋": "2个", "番茄": "1个"}, {}, True, False),
    ("白菜炒肉", {"白菜": "200g", "猪肉": "100g"}, {}, True, False),
    ("模型菜", {"食材": "1份"}, {"quality_source": "model", "quality_diet_type": "meat"}, True, False),
])
def test_classification_distinguishes_seasonings(name, ingredients, tags, protein, vegetable):
    features = MealClassifierSkill().classify(name, ingredients, tags)
    assert (features.is_protein, features.is_veg) == (protein, vegetable)
