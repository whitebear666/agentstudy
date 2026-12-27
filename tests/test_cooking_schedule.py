from models import Meal, MealSet, RecipeMeta
from skills.cooking_profile import build_mealset_timeline, mealset_total_time, _wait_minutes


def test_schedule_preserves_all_steps_and_overlaps_explicit_wait():
    stew = Meal("炖鸡", {}, ["炖45分钟", "检查熟度", "调味", "装盘", "清理锅具"], RecipeMeta(3, 50))
    veg = Meal("青菜", {}, ["洗菜", "切菜", "下锅翻炒"], RecipeMeta(2, 15))
    mealset = MealSet(stew, side=veg)
    timeline = build_mealset_timeline(mealset)
    assert [item.detail for item in timeline if item.title.endswith("炖鸡")] == stew.steps
    assert [item.detail for item in timeline if item.title.endswith("青菜")] == veg.steps
    assert any(item.title == "等待时间备菜：青菜" for item in timeline)
    assert timeline[-1].offset_minutes == mealset_total_time(mealset)
    assert next(item.offset_minutes for item in timeline if item.detail == "检查熟度") >= 45


def test_active_steps_do_not_release_the_cook():
    assert _wait_minutes("翻炒5分钟") == 0
    assert _wait_minutes("煮5分钟后切菜") == 0
    assert _wait_minutes("静置10分钟") == 10
