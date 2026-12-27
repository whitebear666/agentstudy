# skills/meal_classifier.py
"""菜品分类模块。

作用：
    根据菜名、食材和标签判断一道菜是否更像汤、主食、蛋白质主菜或
    配菜。

关联模块：
    skills/meal_composer.py 使用分类结果组合一餐。
    skills/meal_replace.py 使用标签和分类辅助换菜。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class MealFeatures:
    is_staple: bool
    is_soup: bool
    is_protein: bool
    is_veg: bool


class MealClassifierSkill:
    """
    用菜名 + 食材名（以及可选 tags）做轻量分类。
    这是规则型 skill：稳定、可控、无模型成本。
    """

    STAPLE_NAME_KW = ["饭", "粥", "面", "粉", "馒头", "包子", "饼", "吐司", "三明治", "馄饨", "饺", "米线", "年糕"]
    SOUP_NAME_KW = ["汤", "羹", "锅", "煲"]  # 煲/锅不一定是汤，但先弱判断

    PROTEIN_ING_KW = [
        "鸡", "鸭", "鹅", "牛", "羊", "猪", "鱼", "虾", "蟹", "贝",
        "鸡蛋", "鸭蛋", "蛋", "牛奶", "奶", "豆腐", "豆干", "牛腩", "排骨", "鸡胸", "里脊"
    ]
    VEG_ING_KW = [
        "菜", "白菜", "生菜", "菠菜", "西兰花", "花菜", "黄瓜", "西红柿", "番茄", "土豆", "胡萝卜", "洋葱",
        "葱", "姜", "蒜", "香菇", "蘑菇", "青椒", "红椒", "茄子", "豆角", "芹菜"
    ]
    SEASONINGS = ("鸡精", "鸡粉", "蚝油", "鱼露", "鱼香", "虾皮粉", "牛肉粉调味", "鸡汁", "鸡汤粉", "肉桂")

    def classify(self, name: str, ingredients: Dict[str, str], tags: Dict | None = None) -> MealFeatures:
        tags = tags or {}

        n = name.strip()
        ing_names = list(ingredients.keys())

        roles = tags.get("quality_dish_role", []) if tags.get("quality_source") == "model" else []
        is_staple = "staple" in roles or any(k in n for k in self.STAPLE_NAME_KW) or any(any(k in ing for k in ["米", "面"]) for ing in ing_names)
        is_soup = "soup" in roles or bool(tags.get("is_soup")) or any(k in n for k in self.SOUP_NAME_KW)

        protein_ingredients = [ing for ing in ing_names if not any(s in ing for s in self.SEASONINGS)]
        # 旧 protein_level 由全文关键词推断，可能仅命中鸡精等调味料。
        is_protein = any(any(k in ing for k in self.PROTEIN_ING_KW) for ing in protein_ingredients) or (
            tags.get("quality_source") == "model" and tags.get("quality_diet_type") in ("meat", "mixed"))
        # A mixed dish is counted in the protein slot, not twice as both meat and vegetable.
        is_veg = not is_protein and (
            bool(tags.get("vegetable_forward"))
            or any(any(k in ing for k in self.VEG_ING_KW) for ing in ing_names)
        )

        return MealFeatures(
            is_staple=is_staple,
            is_soup=is_soup,
            is_protein=is_protein,
            is_veg=is_veg,
        )
