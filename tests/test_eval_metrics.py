from eval.run_eval import dishes, rate, spicy_level
from models import Meal, MealSet
from skills.ingredient_normalizer import normalize_shopping


def test_rates_do_not_invent_empty_denominators():
    assert rate(0, 0) is None
    assert rate(1, 4) == 0.25


def test_spice_labels_preserve_unknowns():
    assert spicy_level({"spicy": "medium"}) == 2
    assert spicy_level({"spicy": "none"}) == 0
    assert spicy_level({"spicy": "unknown"}) is None
    assert spicy_level({"spicy_level": True}) is None


def test_dishes_include_extras_without_empty_slots():
    main = Meal("豆腐", {"豆腐": "1块"}, [])
    extra = Meal("青菜", {"青菜": "1个"}, [])
    assert dishes(MealSet(main, extras=[extra])) == [main, extra]


def test_dirty_shopping_fixture_is_cleaned():
    assert normalize_shopping({"锅": "1个", "盐": "1g", "食盐": "2g"}) == {"盐": "3g"}
