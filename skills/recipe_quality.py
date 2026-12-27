"""Recipe cleanup and lightweight quality enrichment.

Role:
    Normalizes recipe data imported from open-source datasets, removes noisy
    ingredients/steps, infers extra tags, and scores pantry matches.

Related modules:
    scripts/tag_recipes.py uses this module when rebuilding recipes_tagged.json.
    agent.py uses this module while loading recipes and ranking pantry-friendly
    candidates.
    skills/cooking_profile.py consumes cleaned steps and inferred method tags.
"""

from __future__ import annotations

from datetime import date, datetime
import hashlib
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple


NOISY_STEP_TOKENS = (
    "![",
    "http://",
    "https://",
    "预估烹饪难度",
    "预估卡路里",
    "预计卡路里",
    "小贴士",
)

NOISY_INGREDIENT_TOKENS = (
    "步骤",
    "做法",
    "注意",
    "材料都是",
    "难度",
    "卡路里",
    "tips",
)

METHOD_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "炒": ("炒", "爆炒", "快炒", "煸"),
    "煎": ("煎", "香煎"),
    "炖": ("炖", "焖", "煨", "红烧"),
    "煮": ("煮", "水煮", "汆", "汤", "粥"),
    "蒸": ("蒸", "清蒸"),
    "烤": ("烤", "焗"),
    "拌": ("拌", "凉拌"),
    "炸": ("炸", "油炸"),
    "白灼": ("白灼",),
}

PROTEIN_KEYWORDS = ("鸡", "鸭", "鱼", "虾", "牛", "羊", "猪", "肉", "蛋", "豆腐", "贝")
VEGETABLE_KEYWORDS = ("菜", "瓜", "菇", "笋", "豆角", "土豆", "番茄", "西红柿", "茄子", "菠菜", "白菜")
STAPLE_KEYWORDS = ("米", "面", "粉", "饭", "粥", "馒头", "饼", "吐司", "意面")


def normalize_recipe_name(name: str) -> str:
    value = re.sub(r"\s+", "", str(name or "").strip())
    value = re.sub(r"^[#\-\*\d\.\s、]+", "", value)
    return value[:60]


def normalize_ingredient_name(name: str) -> str:
    value = str(name or "").strip()
    value = re.sub(r"^[\-\*\d\.\s、]+", "", value)
    value = re.sub(r"[：:，,。；;]+$", "", value).strip()
    return value


def is_valid_ingredient_name(name: str) -> bool:
    value = normalize_ingredient_name(name)
    if not value or len(value) > 32:
        return False
    if value.rstrip(".").isdigit():
        return False
    if value in {"*", "-", "?", "!", ".", "、"}:
        return False
    return not any(token.lower() in value.lower() for token in NOISY_INGREDIENT_TOKENS)


def clean_ingredients(ingredients: Any) -> Dict[str, str]:
    if not isinstance(ingredients, dict):
        return {}
    cleaned: Dict[str, str] = {}
    for raw_name, raw_qty in ingredients.items():
        name = normalize_ingredient_name(raw_name)
        if not is_valid_ingredient_name(name):
            continue
        qty = str(raw_qty).strip() if raw_qty is not None else ""
        cleaned[name] = qty or "适量/按需"
    return cleaned


def clean_steps(steps: Any) -> List[str]:
    if not isinstance(steps, list):
        return []
    cleaned: List[str] = []
    seen: set[str] = set()
    for raw in steps:
        step = str(raw or "").strip()
        step = re.sub(r"^\d+[\.\)、\s]+", "", step)
        step = re.sub(r"\s+", " ", step).strip()
        if not step:
            continue
        if any(token in step for token in NOISY_STEP_TOKENS):
            continue
        if len(step) > 180:
            continue
        if step in seen:
            continue
        seen.add(step)
        cleaned.append(step)
    return cleaned


def validate_quality_tags(value: Any) -> Dict[str, Any]:
    """Validate model output at both the labeling and loading boundaries."""
    if not isinstance(value, dict) or not {"spicy_level", "meal_types", "diet_type", "dish_role"} <= value.keys():
        raise ValueError("模型标签缺少字段")
    level, meals, diet, roles = (value[k] for k in ("spicy_level", "meal_types", "diet_type", "dish_role"))
    if level is not None and (type(level) is not int or not 0 <= level <= 3):
        raise ValueError("辣度必须为0到3整数或null")
    if not isinstance(meals, list) or any(not isinstance(x, str) or x not in {"breakfast", "lunch", "dinner"} for x in meals):
        raise ValueError("餐次标签无效")
    if not isinstance(diet, str) or diet not in {"meat", "vegetarian", "mixed", "unknown"}:
        raise ValueError("荤素标签无效")
    if not isinstance(roles, list) or any(not isinstance(x, str) or x not in {"main", "side", "staple", "soup", "snack", "unknown"} for x in roles):
        raise ValueError("菜品角色无效")
    return {"spicy_level": level, "meal_types": sorted(set(meals)), "diet_type": diet, "dish_role": sorted(set(roles))}


def label_input_digest(recipe: dict) -> str:
    """Bind model labels to the exact recipe fields supplied for labeling."""
    payload = {key: recipe.get(key) for key in ("name", "ingredients", "steps")}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _ensure_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


def infer_spice(name: str, ingredients: Dict[str, str], steps: List[str], previous=None) -> str:
    """区分烹饪方式、胡椒与辣椒；无法确定的椒种不推断辣度。"""
    text = " ".join([name, *ingredients.keys(), *steps])
    if any(word in text for word in ("麻辣", "香辣", "重辣", "变态辣")):
        return "hot"
    if any(word in text for word in ("微辣", "少辣")):
        return "mild"
    if previous == "hot":
        return "hot"
    if any(word in text for word in ("辣椒", "辣酱", "辣油", "辣子", "剁椒", "泡椒", "小米椒", "豆瓣酱")):
        return "medium"
    if any(word in name for word in ("水煮肉", "水煮鱼", "水煮牛")):
        return "medium"
    if any(word in name for word in ("青椒", "菜椒", "彩椒", "甜椒")):
        return "unknown"
    if any(word in name for word in ("水煮蛋", "水煮玉米", "椒盐", "黑椒", "黑胡椒", "白胡椒")):
        return "none"
    if any(word in name for word in ("清蒸", "白灼", "清炖", "清炒", "清淡")):
        return "none"
    return previous if previous in {"none", "mild", "medium", "hot"} else "unknown"


def infer_quality_tags(name: str, ingredients: Dict[str, str], steps: List[str], tags: Optional[dict] = None) -> dict:
    tags = dict(tags or {})
    text = " ".join([name, *ingredients.keys(), *steps])

    methods = set(_ensure_list(tags.get("method")))
    for method, keywords in METHOD_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            methods.add(method)
    if methods:
        tags["method"] = sorted(methods)

    meal_types = set(_ensure_list(tags.get("meal_type")))
    if any(keyword in text for keyword in STAPLE_KEYWORDS):
        meal_types.add("breakfast")
    meal_types.update({"lunch", "dinner"})
    tags["meal_type"] = sorted(meal_types)

    styles = set(_ensure_list(tags.get("style")))
    if any(method in methods for method in ("蒸", "煮", "拌", "白灼")):
        styles.add("清淡")
    styles.add("家常")
    tags["style"] = sorted(styles)

    tags["spicy"] = infer_spice(name, ingredients, steps, tags.get("spicy"))

    tags["is_soup"] = bool(tags.get("is_soup")) or any(keyword in name for keyword in ("汤", "羹", "粥"))
    tags["protein_level"] = "high" if any(keyword in text for keyword in PROTEIN_KEYWORDS) else "normal"
    tags["vegetable_forward"] = any(keyword in text for keyword in VEGETABLE_KEYWORDS)
    return tags


def clean_recipe_object(obj: dict) -> Optional[dict]:
    if not isinstance(obj, dict):
        return None
    name = normalize_recipe_name(str(obj.get("name", "")))
    ingredients = clean_ingredients(obj.get("ingredients"))
    steps = clean_steps(obj.get("steps"))
    if not name or not ingredients or not steps:
        return None
    cleaned = dict(obj)
    cleaned["name"] = name
    cleaned["ingredients"] = ingredients
    cleaned["steps"] = steps
    cleaned["tags"] = infer_quality_tags(name, ingredients, steps, obj.get("tags") if isinstance(obj.get("tags"), dict) else {})
    # 模型标签只在来源明确且字段有效时参与排序；已知较高辣度不能被覆盖。
    quality = obj.get("quality_tags")
    if (obj.get("quality_tag_status") == "model" and isinstance(quality, dict)
            and obj.get("quality_input_sha256") == label_input_digest(obj)):
        try:
            quality = validate_quality_tags(quality)
        except ValueError:
            return cleaned
        tags = cleaned["tags"]
        level = quality.get("spicy_level")
        levels = {"none": 0, "mild": 1, "medium": 2, "hot": 3}
        if type(level) is int and 0 <= level <= 3:
            effective = max(level, levels.get(tags.get("spicy"), 0))
            tags["spicy"] = ("none", "mild", "medium", "hot")[effective]
        types = quality.get("meal_types")
        if isinstance(types, list) and types and all(t in ("breakfast", "lunch", "dinner") for t in types):
            tags["meal_type"] = sorted(set(types))
        if quality.get("diet_type") in ("meat", "vegetarian", "mixed", "unknown"):
            tags["quality_diet_type"] = quality["diet_type"]
        roles = quality.get("dish_role")
        if isinstance(roles, list) and all(r in ("main", "side", "staple", "soup", "snack", "unknown") for r in roles):
            tags["quality_dish_role"] = list(roles)
        tags["quality_source"] = "model"
    return cleaned


def pantry_expiry_priority(pantry: Any, today: Optional[date] = None) -> Dict[str, int]:
    if not isinstance(pantry, dict):
        return {}
    today = today or date.today()
    priorities: Dict[str, int] = {}
    for name, raw in pantry.items():
        key = str(name).strip()
        if not key:
            continue
        priority = 3
        expiry_value = raw.get("expiry_date") if isinstance(raw, dict) else None
        if expiry_value:
            try:
                expiry = datetime.fromisoformat(str(expiry_value)).date()
                days_left = (expiry - today).days
                if days_left < 0:
                    priority = 0
                elif days_left <= 3:
                    priority = 12
                elif days_left <= 7:
                    priority = 7
                else:
                    priority = 4
            except ValueError:
                priority = 3
        if priority:
            priorities[key] = priority
    return priorities


def pantry_match_score(ingredient_names: Iterable[str], pantry_priorities: Dict[str, int]) -> int:
    score = 0
    for ingredient in ingredient_names:
        for stock_name, priority in pantry_priorities.items():
            if stock_name == ingredient or stock_name in ingredient or ingredient in stock_name:
                score += priority
                break
    return score
