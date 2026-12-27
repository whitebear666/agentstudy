"""菜单生成核心模块。

作用：
    读取菜谱数据，根据用户偏好生成多天早/中/晚餐计划，并输出
    meal_plan.md、shopping_list.json、prefs.json 等结果文件。

关联模块：
    models.py 提供 UserPrefs、Meal、MealSet、DayPlan。
    tools.py 负责 JSON/文本文件读写。
    skills/meal_composer.py 负责从候选菜中组合一餐。
    skills/cooking_profile.py 负责难度、预计时间、评分和时间线。
    agent_controller.py 在聊天 UI 中调用本模块完成生成。
"""

# agent.py
from __future__ import annotations

import random
import re
from copy import deepcopy
from datetime import date, timedelta
from typing import Any, Dict, List, Tuple, Optional

from models import UserPrefs, Meal, DayPlan, MealSet
from tools import ROOT, ReadJsonTool, WriteJsonTool, WriteTextTool
from skills.meal_composer import MealComposerSkill, CandidateMeal
from skills.cooking_profile import build_mealset_timeline, build_recipe_meta, mealset_total_time, stars
from skills.ingredient_normalizer import ALIASES, matches_avoid
from skills.recipe_quality import clean_recipe_object, pantry_expiry_priority, pantry_match_score
from skills.ingredient_normalizer import normalize_shopping

DEFAULT_RECIPE_DB = [
    Meal(
        name="西红柿炒蛋",
        ingredients={"鸡蛋": "3个", "西红柿": "2个", "葱": "少许"},
        steps=["西红柿切块，鸡蛋打散。", "热锅下油炒鸡蛋盛出。", "炒西红柿出汁，回锅鸡蛋，加盐调味。"],
    ),
    Meal(
        name="土豆炖鸡胸",
        ingredients={"鸡胸肉": "300g", "土豆": "2个", "姜": "2片", "蒜": "2瓣"},
        steps=["鸡胸切块焯水。", "土豆切块。", "下姜蒜炒香，加入鸡胸和土豆，加水炖至软烂。"],
    ),
]


def _get_tags(obj: dict) -> dict:
    tags = obj.get("tags")
    return tags if isinstance(tags, dict) else {}


def _tag_list(tags: dict, key: str) -> List[str]:
    v = tags.get(key, [])
    if isinstance(v, list):
        return [str(x) for x in v]
    return []


def _tag_str(tags: dict, key: str) -> str:
    v = tags.get(key)
    return str(v) if isinstance(v, str) else ""


_SHOPPING_QUANTITY = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(g|克|kg|千克|公斤|斤|两|ml|毫升|L|升|个|只|根|瓣|片|块|颗)\s*$", re.IGNORECASE)


def _parse_shopping_quantity(value: str) -> Optional[Tuple[float, str]]:
    match = _SHOPPING_QUANTITY.fullmatch(str(value))
    if not match:
        return None
    return float(match.group(1)), match.group(2).lower()


def _format_shopping_quantity(amount: float, unit: str) -> str:
    display = f"{amount:g}"
    return f"{display}{unit}"


def _scale_ingredient_quantity(value: str, people: int, base_servings: Optional[int]) -> str:
    parsed = _parse_shopping_quantity(value)
    if parsed is None or base_servings is None:
        return f"数据不足（原菜谱：{value}）"
    amount, unit = parsed
    return _format_shopping_quantity(amount * max(1, people) / base_servings, unit)


def _is_valid_ingredient_name(name: str) -> bool:
    value = name.strip()
    if not value:
        return False
    if value in {"*", "-", "?", "!", ".", "。"}:
        return False
    if value.rstrip(".").isdigit():
        return False
    if len(value) > 40:
        return False
    noisy_tokens = ("注意", "材料都是", "步骤", "做法", "难度", "卡路里")
    return not any(token in value for token in noisy_tokens)


def _shopping_categories(shopping: Dict[str, str]) -> Dict[str, List[str]]:
    categories: Dict[str, List[str]] = {
        "蔬菜区": [],
        "肉蛋奶/蛋白质": [],
        "主食区": [],
        "调料区": [],
        "其他": [],
    }
    rules = {
        "蔬菜区": ("菜", "瓜", "豆角", "土豆", "番茄", "西红柿", "葱", "姜", "蒜", "椒", "蘑菇", "菇"),
        "肉蛋奶/蛋白质": ("肉", "鸡", "蛋", "鱼", "虾", "牛", "羊", "猪", "豆腐"),
        "主食区": ("米", "面", "饭", "粉", "饼", "馒头", "粥"),
        "调料区": ("盐", "糖", "油", "酱", "醋", "料酒", "蚝油", "味精", "胡椒"),
    }
    for ingredient in shopping:
        target = "其他"
        for category, keywords in rules.items():
            if any(keyword in ingredient for keyword in keywords):
                target = category
                break
        categories[target].append(ingredient)
    return {key: value for key, value in categories.items() if value}


def _shopping_payload(shopping: Dict[str, str]) -> Dict[str, Any]:
    return {
        "items": shopping,
        "categories": _shopping_categories(shopping),
    }


def _stock_names(fridge: Any, pantry: Any) -> List[str]:
    names: List[str] = []
    if isinstance(fridge, dict):
        for value in fridge.values():
            if isinstance(value, list):
                names.extend(str(item).strip() for item in value if str(item).strip())
            elif isinstance(value, dict):
                names.extend(str(item).strip() for item in value.keys() if str(item).strip())
    if isinstance(pantry, dict):
        names.extend(str(name).strip() for name in pantry.keys() if str(name).strip())
    return list(dict.fromkeys(names))


def _stock_priority(fridge: Any, pantry: Any) -> Dict[str, int]:
    priority = pantry_expiry_priority(pantry)
    if isinstance(fridge, dict):
        for name in _stock_names(fridge, {}):
            priority.setdefault(name, 2)
    return priority


def _subtract_pantry(shopping: Dict[str, str], pantry: Any, on_date: date | None = None) -> Dict[str, str]:
    """仅扣除同名且单位可换算的明确库存；未知数量保留在采购清单。"""
    if not isinstance(pantry, dict):
        return shopping
    units = {"g": ("mass", 1), "克": ("mass", 1), "kg": ("mass", 1000),
             "千克": ("mass", 1000), "公斤": ("mass", 1000), "斤": ("mass", 500),
             "两": ("mass", 50), "ml": ("volume", 1), "毫升": ("volume", 1),
             "l": ("volume", 1000), "升": ("volume", 1000)}
    available = {}
    for name, item in pantry.items():
        if not isinstance(item, dict):
            continue
        expiry = item.get("expiry_date")
        if expiry:
            try:
                if date.fromisoformat(str(expiry)[:10]) < (on_date or date.today()):
                    continue
            except ValueError:
                continue
        try:
            amount = float(item["quantity"])
            unit = str(item["unit"]).strip().lower()
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 < amount < float("inf"):
            continue
        name = ALIASES.get(str(name).strip(), str(name).strip())
        group, factor = units.get(unit, (unit, 1))
        key = (name, group)
        available[key] = available.get(key, 0) + amount * factor
    result = {}
    for name, quantity in shopping.items():
        parsed = _parse_shopping_quantity(quantity)
        if not parsed:
            result[name] = quantity
            continue
        amount, unit = parsed
        group, factor = units.get(unit, (unit, 1))
        stock = available.get((ALIASES.get(name, name), group), 0)
        remaining = max(0, amount - stock / factor)
        if remaining > 1e-9:
            result[name] = _format_shopping_quantity(remaining, unit)
    return result


def _is_recipe_meta_step(text: str) -> bool:
    return any(token in text for token in ["预估烹饪难度", "预估卡路里", "预计卡路里"])


class GroceryMealAgent:
    def __init__(self, seed: int | None = None, planning_start: date | None = None):
        self.output_dir = str(ROOT / "output")
        self.read_json = ReadJsonTool()
        self.write_json = WriteJsonTool()
        self.write_text = WriteTextTool()

        self._rng = random.Random(seed)
        self.planning_start = planning_start

        self.recipe_db: List[Meal] = []
        self.recipe_meta: Dict[str, dict] = {}
        self.last_schedule_notes: List[str] = []
        self.last_time_warnings: List[dict] = []

        from llm_qwen import get_config_value

        configured_recipes = get_config_value("MEAL_AGENT_RECIPE_FILE")
        primary = (ROOT / configured_recipes).resolve() if configured_recipes else ROOT / "data" / "recipes_tagged.json"
        if configured_recipes and not primary.is_file():
            raise ValueError("配置的菜谱文件不存在")
        self._load_recipes_with_fallback(
            primary_path=str(primary),
            fallback_path=str(ROOT / "data" / "recipes.json"),
        )

        self.composer = MealComposerSkill()

    def _load_recipes_with_fallback(self, primary_path: str, fallback_path: str) -> None:
        try:
            raw = self.read_json.run(primary_path)
            meals, meta = self._parse_recipes_with_meta(raw)
            if meals:
                self.recipe_db, self.recipe_meta = meals, meta
                return
            if primary_path != str(ROOT / "data" / "recipes_tagged.json"):
                raise ValueError("配置的菜谱文件不包含有效菜谱")
        except Exception:
            if primary_path != str(ROOT / "data" / "recipes_tagged.json"):
                raise ValueError("配置的菜谱文件无效") from None

        try:
            raw = self.read_json.run(fallback_path)
            meals, meta = self._parse_recipes_with_meta(raw)
            if meals:
                self.recipe_db, self.recipe_meta = meals, meta
                return
        except Exception:
            pass

        self.recipe_db = deepcopy(DEFAULT_RECIPE_DB)
        self.recipe_meta = {m.name: {} for m in self.recipe_db}

    def _parse_recipes_with_meta(self, raw: Any) -> Tuple[List[Meal], Dict[str, dict]]:
        if not isinstance(raw, list):
            raise ValueError("recipes json must be a list")

        meals: List[Meal] = []
        meta: Dict[str, dict] = {}

        for obj in raw:
            if not isinstance(obj, dict):
                continue
            cleaned = clean_recipe_object(obj)
            if not cleaned:
                continue
            name = cleaned.get("name")
            ingredients = cleaned.get("ingredients")
            steps = cleaned.get("steps")

            if not isinstance(name, str) or not name.strip():
                continue
            if not isinstance(ingredients, dict) or not ingredients:
                continue
            if not isinstance(steps, list) or not steps:
                continue

            ing2: Dict[str, str] = {}
            for k, v in ingredients.items():
                if not isinstance(k, str) or not k.strip():
                    continue
                ingredient_name = k.strip()
                if not _is_valid_ingredient_name(ingredient_name):
                    continue
                ing2[ingredient_name] = str(v).strip() if v is not None else "适量/按需"
            if not ing2:
                continue

            steps2 = [str(s).strip() for s in steps if str(s).strip()]
            if not steps2:
                continue

            nm = name.strip()
            tags = _get_tags(cleaned)
            raw_servings = cleaned.get("base_servings", tags.get("base_servings"))
            servings = raw_servings if isinstance(raw_servings, int) and 1 <= raw_servings <= 20 else None
            meals.append(Meal(name=nm, ingredients=ing2, steps=steps2, meta=build_recipe_meta(nm, steps2, tags),
                              tags=tags, base_servings=servings,
                              quantities_partial=cleaned.get("base_servings_source") == "source_partial"))
            meta[nm] = tags

        return meals, meta

    def _filter_recipes(self, avoid: List[str] | None) -> List[Meal]:
        if not avoid:
            return self.recipe_db
        return [recipe for recipe in self.recipe_db if not matches_avoid(recipe.name, recipe.ingredients, avoid)]

    def _prefer_by_style(self, meals: List[Meal], style: Optional[str]) -> List[Meal]:
        """
        通用偏好排序：根据 style 字符串排序菜品。
        style 可以是 None / "清淡" / "川菜" / "家常" / "微辣" 等任意字符串。
        """
        if not style:
            return meals

        style_str = (style or "").strip()

        def score(meal: Meal) -> int:
            tags = self.recipe_meta.get(meal.name, {})
            styles = set(_tag_list(tags, "style"))
            spicy = _tag_str(tags, "spicy")
            methods = set(_tag_list(tags, "method"))

            s = 0
            if "清淡" in style_str:
                if "清淡" in styles:
                    s += 6
                if spicy in ("none", "mild"):
                    s += 3
                if methods & {"蒸", "煮", "拌"}:
                    s += 1

            if ("川" in style_str) or ("辣" in style_str) or ("微辣" in style_str):
                if "川湘" in styles:
                    s += 6
                if spicy in ("medium", "hot"):
                    s += 3

            if "家常" in style_str:
                if "家常" in styles:
                    s += 3

            return s

        scored = [(score(m), m) for m in meals]
        if all(s == 0 for s, _ in scored):
            return meals

        scored.sort(key=lambda x: x[0], reverse=True)
        return [m for _, m in scored]

    def _prefer_favorites(self, meals: List[Meal], favorites: Optional[List[str]]) -> List[Meal]:
        if not favorites:
            return meals
        favorite_terms = [item.strip() for item in favorites if str(item).strip()]
        if not favorite_terms:
            return meals

        def score(meal: Meal) -> int:
            return max((10 if term == meal.name else 6 if term in meal.name or meal.name in term else 0) for term in favorite_terms)

        return sorted(meals, key=score, reverse=True)

    def _filter_known_spicy(self, meals: List[Meal], style: Optional[str]) -> List[Meal]:
        """清淡餐不使用已知中辣或重辣菜，未知辣度仍保留为未知。"""
        if not style or "清淡" not in style:
            return meals
        return [m for m in meals if _tag_str(self.recipe_meta.get(m.name, {}), "spicy") not in ("medium", "hot")]

    def _avoid_recent_and_feedback(self, meals: List[Meal], recent: Optional[List[str]], disliked: Optional[List[str]]) -> List[Meal]:
        recent_terms = [item.strip() for item in (recent or []) if str(item).strip()]
        disliked_terms = [item.strip() for item in (disliked or []) if str(item).strip()]
        if not recent_terms and not disliked_terms:
            return meals

        if recent_terms:
            remaining = [
                meal for meal in meals
                if not any(term == meal.name or term in meal.name or meal.name in term for term in recent_terms)
            ]
            if remaining:
                meals = remaining

        def penalty(meal: Meal) -> int:
            value = 0
            for term in disliked_terms:
                if term == meal.name or term in meal.name or meal.name in term:
                    value += 12
            return value

        return sorted(meals, key=penalty)

    def _prefer_by_health_goal(self, meals: List[Meal], goal: Optional[str]) -> List[Meal]:
        if not goal:
            return meals
        goal = goal.strip()

        def score(meal: Meal) -> int:
            tags = self.recipe_meta.get(meal.name, {})
            methods = set(_tag_list(tags, "method"))
            text = meal.name + " " + " ".join(meal.ingredients.keys())
            s = 0
            if "减脂" in goal or "控糖" in goal or "少油" in goal:
                if methods & {"蒸", "煮", "拌", "白灼"}:
                    s += 5
                if methods & {"炸", "煎", "红烧"}:
                    s -= 4
                if any(word in text for word in ["蔬菜", "青菜", "白菜", "西兰花", "豆腐", "鱼"]):
                    s += 2
            if "增肌" in goal or "高蛋白" in goal:
                if any(word in text for word in ["鸡", "鱼", "虾", "牛肉", "鸡蛋", "豆腐"]):
                    s += 5
            return s

        return sorted(meals, key=score, reverse=True)

    def _prefer_by_stock(self, meals: List[Meal], stock_priority: Dict[str, int]) -> List[Meal]:
        if not stock_priority:
            return meals
        return sorted(
            meals,
            key=lambda meal: pantry_match_score(meal.ingredients.keys(), stock_priority),
            reverse=True,
        )

    def _prefer_by_today_status(self, meals: List[Meal], status: Optional[Dict[str, object]]) -> List[Meal]:
        if not status:
            return meals
        energy = str(status.get("energy", "normal"))
        time_limit = int(status.get("time_limit", 0) or 0)
        appetite = str(status.get("appetite", ""))
        weather = str(status.get("weather", ""))
        temperature = status.get("temperature_c")
        environment = status.get("environment") if isinstance(status.get("environment"), dict) else {}

        def score(meal: Meal) -> int:
            value = 0
            minutes = meal.meta.cook_time_minutes or 25
            difficulty = meal.meta.difficulty or 2
            if time_limit:
                value += 8 if minutes <= time_limit else -min(12, (minutes - time_limit) // 5 + 2)
            if energy == "low":
                value += max(0, 5 - difficulty * 2)
                value -= max(0, minutes - 30) // 10
            elif energy == "high":
                value += max(0, difficulty - 2)
            if appetite == "light" and any(word in meal.name for word in ("清蒸", "白灼", "凉拌", "青菜", "豆腐", "汤")):
                value += 3
            if appetite == "hearty" and any(word in meal.name for word in ("炖", "红烧", "肉", "鱼", "鸡")):
                value += 2
            if (weather in {"rain", "snow", "storm"} or (isinstance(temperature, (int, float)) and temperature <= 10)) and any(
                word in meal.name for word in ("汤", "粥", "炖", "煲")
            ):
                value += 2
            if isinstance(temperature, (int, float)) and temperature >= 30 and any(
                word in meal.name for word in ("凉拌", "沙拉", "蒸", "白灼")
            ):
                value += 2
            room_temperature = environment.get("temperature_c")
            humidity = environment.get("humidity_percent")
            if ((isinstance(room_temperature, (int, float)) and room_temperature >= 28)
                    or (isinstance(humidity, (int, float)) and humidity >= 75)):
                if any(word in meal.name for word in ("凉拌", "沙拉", "蒸", "白灼", "青菜")):
                    value += 2
            if environment.get("air_quality") == "poor":
                if any(word in meal.name for word in ("蒸", "煮", "炖", "汤")):
                    value += 3
                if any(word in meal.name for word in ("煎", "炸", "烧烤", "爆炒")):
                    value -= 3
            return value

        return sorted(meals, key=score, reverse=True)

    def _pool(self, meals: List[Meal], meal_type: str) -> List[Meal]:
        # 用 tags.meal_type 分池；没有 tags 就返回全量（不强依赖）
        pool = []
        for m in meals:
            tags = self.recipe_meta.get(m.name, {})
            types = set(_tag_list(tags, "meal_type"))
            if types and meal_type in types:
                pool.append(m)
        return pool or meals

    def _as_candidates(self, meals: List[Meal]) -> List[CandidateMeal]:
        return [CandidateMeal(meal=m, tags=self.recipe_meta.get(m.name, {})) for m in meals]

    @staticmethod
    def _rank_candidate_pool(meals: List[Meal], ranked_names: List[str]) -> List[Meal]:
        if not ranked_names:
            return meals
        rank = {name: index for index, name in enumerate(ranked_names)}
        return sorted(meals, key=lambda meal: rank.get(meal.name, len(rank)))

    @staticmethod
    def _weekday_dinner_candidates(candidates: List[CandidateMeal]) -> List[CandidateMeal]:
        quick = [
            candidate for candidate in candidates
            if candidate.meal.meta.cook_time_minutes is not None
            and 0 < candidate.meal.meta.cook_time_minutes <= 20
        ]
        return quick

    @staticmethod
    def _dinner_candidates_for_date(
        dinner_date: date,
        weekday_candidates: List[CandidateMeal],
        regular_candidates: List[CandidateMeal],
    ) -> List[CandidateMeal]:
        return weekday_candidates if dinner_date.weekday() < 5 else regular_candidates

    def _compose_dinner(self, prefs, candidates, used_names, shape, weekday):
        if weekday:
            candidates = [c for c in candidates if c.meal.meta.cook_time_minutes is not None
                          and 0 < c.meal.meta.cook_time_minutes <= 20]
            if not candidates:
                raise ValueError("没有预计20分钟内可完成的工作日晚餐菜品，请调整规划日期")
        return self._compose_dinner_candidates(prefs, candidates, used_names, shape, weekday)

    def _compose_dinner_candidates(self, prefs, candidates, used_names, shape, weekday):
        """工作日按整餐时间挑选；无可行组合时保留最短方案并提示。"""
        if not weekday or not candidates:
            return self.composer.compose_mealset(prefs=prefs, candidates=candidates, used_names=used_names, **shape)
        best = None
        for offset in range(min(12, len(candidates))):
            pool = candidates[offset:] + candidates[:offset]
            used = set(used_names)
            mealset = self.composer.compose_mealset(prefs=prefs, candidates=pool, used_names=used, **shape)
            counted = [m for m in (mealset.main, mealset.side, *mealset.extras) if m]
            features = [self.composer.classifier.classify(m.name, m.ingredients, m.tags) for m in counted]
            matches = (prefs.dish_count is None or len(counted) == prefs.dish_count) and (
                prefs.meat_count is None or sum(f.is_protein for f in features) == prefs.meat_count
            ) and (prefs.vegetable_count is None or sum(f.is_veg for f in features) == prefs.vegetable_count)
            if not matches:
                continue
            minutes = mealset_total_time(mealset)
            if best is None or minutes < best[0]:
                best = (minutes, mealset, used)
            if minutes <= 20:
                break
        if best is None:
            return self.composer.compose_mealset(prefs=prefs, candidates=candidates, used_names=used_names, **shape)
        minutes, mealset, used = best
        used_names.update(used)
        return mealset

    def _meal_shape(self, prefs: UserPrefs, meal_type: str) -> Dict[str, bool]:
        """把用户的一餐几道菜、几荤几素偏好映射到现有 MealSet 槽位。"""
        if meal_type == "breakfast":
            return {
                "want_side": False,
                "want_soup": False,
                "want_staple": True,
                "prefer_protein": prefs.meat_count != 0,
            }

        dish_count = prefs.dish_count if prefs.dish_count is not None else 3
        vegetable_count = prefs.vegetable_count
        meat_count = prefs.meat_count

        want_side = dish_count >= 2 or (vegetable_count is not None and vegetable_count >= 1)
        want_soup = dish_count >= 3
        want_staple = True
        prefer_protein = meat_count != 0

        if vegetable_count == 0:
            want_side = False
        if dish_count <= 1:
            want_side = False
            want_soup = False
        elif dish_count == 2:
            want_soup = False

        if meat_count is not None or vegetable_count is not None:
            want_soup = False

        occupied_dishes = 1 + int(want_side) + int(want_soup)
        return {
            "want_side": want_side,
            "want_soup": want_soup,
            "want_staple": want_staple,
            "prefer_protein": prefer_protein,
            "extra_count": max(0, dish_count - occupied_dishes),
            "target_meat_count": meat_count,
            "target_vegetable_count": vegetable_count,
        }

    def plan(
        self, prefs: UserPrefs, fridge_path: str | None = None, pantry_data=None,
        retry_index: int = 0, candidate_rankings: Optional[Dict[str, List[str]]] = None,
    ) -> Tuple[List[DayPlan], Dict[str, str]]:
        fridge_path = fridge_path or str(ROOT / "data" / "fridge.json")
        fridge = {}
        pantry = {}
        # 显式传入账号库存时，不混入旧版共享冰箱（包括空库存）。
        if pantry_data is None:
            try:
                fridge = self.read_json.run(fridge_path)
            except Exception:
                fridge = {}
        if pantry_data is not None:
            pantry = pantry_data
        else:
            try:
                pantry = self.read_json.run(str(ROOT / "data" / "pantry.json"))
            except Exception:
                pantry = {}

        meals = self._filter_recipes(prefs.avoid)
        if not meals:
            meals = [meal for meal in DEFAULT_RECIPE_DB if not matches_avoid(meal.name, meal.ingredients, prefs.avoid)]
        if not meals:
            raise ValueError("没有符合忌口要求的菜谱，请调整条件或补充菜谱")

        stock_priority = _stock_priority(fridge, pantry)
        if prefs.clear_inventory_mode:
            stock_priority = {name: value + 10 for name, value in stock_priority.items()}

        # 每一餐用自己的 style，如果没有则回退到全局 cuisine
        breakfast_style = prefs.breakfast_style or prefs.cuisine
        lunch_style = prefs.lunch_style or prefs.cuisine
        dinner_style = prefs.dinner_style or prefs.cuisine

        # 分别排序：餐次风格、健康目标、库存临期命中、收藏偏好逐层加权。
        meals_breakfast = self._prefer_favorites(
            self._avoid_recent_and_feedback(
                self._prefer_by_stock(
                    self._prefer_by_today_status(self._prefer_by_health_goal(self._prefer_by_style(meals, breakfast_style), prefs.health_goal), prefs.today_status),
                    stock_priority,
                ),
                prefs.recent_recipes,
                prefs.feedback_avoid_recipes,
            ),
            prefs.favorite_recipes,
        )
        meals_lunch = self._prefer_favorites(
            self._avoid_recent_and_feedback(
                self._prefer_by_stock(
                    self._prefer_by_today_status(self._prefer_by_health_goal(self._prefer_by_style(meals, lunch_style), prefs.health_goal), prefs.today_status),
                    stock_priority,
                ),
                prefs.recent_recipes,
                prefs.feedback_avoid_recipes,
            ),
            prefs.favorite_recipes,
        )
        meals_dinner = self._prefer_favorites(
            self._avoid_recent_and_feedback(
                self._prefer_by_stock(
                    self._prefer_by_today_status(self._prefer_by_health_goal(self._prefer_by_style(meals, dinner_style), prefs.health_goal), prefs.today_status),
                    stock_priority,
                ),
                prefs.recent_recipes,
                prefs.feedback_avoid_recipes,
            ),
            prefs.favorite_recipes,
        )

        # 再分池（按 meal_type 标签）
        breakfast_pool = self._filter_known_spicy(self._pool(meals_breakfast, "breakfast"), breakfast_style)
        lunch_pool = self._filter_known_spicy(self._pool(meals_lunch, "dinner"), lunch_style)
        dinner_pool = self._filter_known_spicy(self._pool(meals_dinner, "dinner"), dinner_style)
        if not all((breakfast_pool, lunch_pool, dinner_pool)):
            raise ValueError("没有符合清淡要求的餐次菜谱，请调整偏好或补充菜谱")

        for pool_name, pool in (("breakfast", breakfast_pool), ("lunch", lunch_pool), ("dinner", dinner_pool)):
            ranked_names = (candidate_rankings or {}).get(pool_name, [])
            if ranked_names:
                pool[:] = self._rank_candidate_pool(pool, ranked_names)

        # 取前 N 做候选，既贴近偏好又保多样性
        def candidate_window(pool, limit):
            offset = min(max(0, retry_index) * 40, max(0, len(pool) - 1))
            return self._as_candidates(pool[offset:offset + limit])

        bf_candidates = candidate_window(breakfast_pool, 260)
        lunch_candidates = candidate_window(lunch_pool, 520)
        dinner_candidates = candidate_window(dinner_pool, 520)
        weekday_dinner_candidates = self._weekday_dinner_candidates(dinner_candidates)
        self.last_schedule_notes = []
        self.last_time_warnings = []
        planning_start = self.planning_start or date.today()
        has_weekday = any((planning_start + timedelta(days=i)).weekday() < 5 for i in range(prefs.days))
        if has_weekday:
            self.last_schedule_notes.append("工作日晚餐仅推荐单菜预计20分钟内的菜品，整餐时间另行估算；周末放宽")
        if has_weekday and not any(
            candidate.meal.meta.cook_time_minutes is not None
            and 0 < candidate.meal.meta.cook_time_minutes <= 20
            for candidate in dinner_candidates
        ):
            self.last_schedule_notes.append("没有预计20分钟内的工作日晚餐候选")

        day_plans: List[DayPlan] = []
        used_names: set[str] = set()
        breakfast_shape = self._meal_shape(prefs, "breakfast")
        lunch_shape = self._meal_shape(prefs, "lunch")
        dinner_shape = self._meal_shape(prefs, "dinner")

        for i in range(prefs.days):
            def day_candidates(pool, kind):
                names = (candidate_rankings or {}).get(f"{i + 1}:{kind}", [])
                if not names:
                    return pool
                rank = {name: index for index, name in enumerate(names)}
                return sorted(pool, key=lambda candidate: rank.get(candidate.meal.name, len(rank)))

            # 早餐：一般也给主食；汤可选（粥/汤本身也会被 classifier 当 soup/staple）
            breakfast = self.composer.compose_mealset(
                prefs=prefs,
                candidates=day_candidates(bf_candidates, "breakfast"),
                used_names=used_names,
                **breakfast_shape,
            )

            lunch = self.composer.compose_mealset(
                prefs=prefs,
                candidates=day_candidates(lunch_candidates, "lunch"),
                used_names=used_names,
                **lunch_shape,
            )

            dinner_date = planning_start + timedelta(days=i)
            dinner_pool_for_day = self._dinner_candidates_for_date(
                dinner_date, weekday_dinner_candidates, dinner_candidates
            )
            dinner_pool_for_day = day_candidates(dinner_pool_for_day, "dinner")
            dinner = self._compose_dinner(prefs, dinner_pool_for_day, used_names, dinner_shape,
                                          dinner_date.weekday() < 5)

            day_plans.append(DayPlan(day_index=i + 1, breakfast=breakfast, lunch=lunch, dinner=dinner))

        # 合并购物清单（仍然 MVP：不累加数量）
        need: Dict[str, str] = {}

        def add_mealset(ms: MealSet) -> None:
            for meal in [ms.main, ms.side, ms.staple, ms.soup, *ms.extras]:
                if not meal:
                    continue
                for k, v in meal.ingredients.items():
                    if not _is_valid_ingredient_name(k):
                        continue
                    quantity = _scale_ingredient_quantity(v, prefs.people, meal.base_servings)
                    if k not in need:
                        need[k] = quantity
                    elif need[k].startswith("数据不足") or quantity.startswith("数据不足"):
                        need[k] = f"数据不足（含糊用量：{v}）"
                    else:
                        previous = _parse_shopping_quantity(need[k])
                        current = _parse_shopping_quantity(quantity)
                        if previous and current and previous[1] == current[1]:
                            need[k] = _format_shopping_quantity(previous[0] + current[0], previous[1])
                        else:
                            need[k] = f"数据不足（单位不一致：{need[k]}；{quantity}）"

        for dp in day_plans:
            add_mealset(dp.breakfast)
            add_mealset(dp.lunch)
            add_mealset(dp.dinner)

        limit = (prefs.today_status or {}).get("time_limit")
        if type(limit) in (int, float) and limit > 0:
            for day in day_plans:
                for kind in ("breakfast", "lunch", "dinner"):
                    minutes = mealset_total_time(getattr(day, kind))
                    if minutes > limit:
                        self.last_time_warnings.append({"day": day.day_index, "meal": kind,
                                                        "minutes": minutes, "limit": limit})
        if self.last_time_warnings:
            self.last_schedule_notes.append("部分整餐预计时间超过今日可用时间，请调整菜数或预留更多时间")
        return day_plans, _subtract_pantry(normalize_shopping(need), pantry, self.planning_start)

    def render_markdown(self, prefs: UserPrefs, plans: List[DayPlan]) -> str:
        lines: List[str] = []
        lines.append(f"# {prefs.days} 天食谱规划（{prefs.people}人）")
        lines.append("")
        lines.append("## 偏好/约束")
        lines.append(f"- 人数：{prefs.people}")
        lines.append(f"- 天数：{prefs.days}")
        lines.append(f"- 菜系：{prefs.cuisine}")
        if prefs.dish_count is not None:
            lines.append(f"- 每餐菜数：{prefs.dish_count} 道")
        if prefs.meat_count is not None or prefs.vegetable_count is not None:
            meat = prefs.meat_count if prefs.meat_count is not None else "未指定"
            vegetable = prefs.vegetable_count if prefs.vegetable_count is not None else "未指定"
            lines.append(f"- 荤素搭配：{meat} 荤 / {vegetable} 素")
        if prefs.breakfast_style:
            lines.append(f"- 早餐偏好：{prefs.breakfast_style}")
        if prefs.lunch_style:
            lines.append(f"- 午餐偏好：{prefs.lunch_style}")
        if prefs.dinner_style:
            lines.append(f"- 晚餐偏好：{prefs.dinner_style}")
        lines.append(f"- 忌口/过敏：{', '.join(prefs.avoid) if prefs.avoid else '无'}")
        if prefs.clear_inventory_mode:
            lines.append("- 清库存模式：开启，优先使用库存/临期食材")
        if prefs.recent_recipes:
            lines.append(f"- 最近吃过：{', '.join(prefs.recent_recipes[:8])}")
        lines.append("")

        def render_mealset(title: str, ms: MealSet) -> None:
            lines.append(f"### {title}")
            total_time = mealset_total_time(ms)
            if total_time:
                lines.append(f"- 本餐预计耗时：约 {total_time} 分钟")
                timeline = build_mealset_timeline(ms)
                if timeline:
                    lines.append("- 建议时间规划：")
                    for item in timeline:
                        lines.append(f"  - T+{item.offset_minutes} 分钟：{item.title}")
                lines.append("")

            parts = [("主菜", ms.main), ("配菜", ms.side), ("主食", ms.staple), ("汤", ms.soup)]
            parts.extend((f"加菜{index + 1}", meal) for index, meal in enumerate(ms.extras))
            for part_name, meal in parts:
                if not meal:
                    continue
                lines.append(f"#### {part_name}：{meal.name}")
                if meal.meta:
                    difficulty = stars(meal.meta.difficulty)
                    cook_time = meal.meta.cook_time_minutes or 25
                    score = meal.meta.score or 4.0
                    source_label = "原文提取" if meal.meta.time_source == "parsed" else "规则估算"
                    lines.append(f"- 难度：{difficulty}（{meal.meta.difficulty or 1}/5）")
                    lines.append(f"- 预计时间：约 {cook_time} 分钟（{source_label}）")
                    lines.append(f"- 推荐评分：{score:.1f}/5")

                tags = self.recipe_meta.get(meal.name, {})
                if tags:
                    styles = ",".join(_tag_list(tags, "style"))
                    methods = ",".join(_tag_list(tags, "method"))
                    spicy = _tag_str(tags, "spicy") or "unknown"
                    extra = []
                    if styles:
                        extra.append(f"风格:{styles}")
                    if methods:
                        extra.append(f"做法:{methods}")
                    if spicy:
                        extra.append(f"辣度:{spicy}")
                    if extra:
                        lines.append(f"- 标签：{' | '.join(extra)}")

                lines.append("- 食材：")
                for ing, qty in meal.ingredients.items():
                    lines.append(f"  - {ing}：{qty}")
                lines.append("- 步骤：")
                visible_steps = [s for s in meal.steps if not _is_recipe_meta_step(s)]
                for s in visible_steps[:12]:
                    lines.append(f"  1. {s}")
                if len(visible_steps) > 12:
                    lines.append("  1. （步骤较长，已省略部分…）")
                lines.append("")

        for dp in plans:
            lines.append(f"## Day {dp.day_index}")
            render_mealset("早餐", dp.breakfast)
            render_mealset("午餐", dp.lunch)
            render_mealset("晚餐", dp.dinner)

        return "\n".join(lines)

    def show_current_menu(self, day_plans: List[DayPlan]) -> str:
        """
        生成当前菜单的文本表示，供用户查看和决定替换哪一餐。
        """
        if not day_plans:
            return "暂无生成的菜单。"

        lines = ["# 当前菜单规划\n"]
        for plan in day_plans:
            lines.append(f"## 第 {plan.day_index} 天")

            # 早餐
            breakfast_main = plan.breakfast.main.name if plan.breakfast.main else "无"
            lines.append(f"- **早餐**：{breakfast_main}")

            # 午餐
            lunch_main = plan.lunch.main.name if plan.lunch.main else "无"
            lines.append(f"- **午餐**：{lunch_main}")

            # 晚餐
            dinner_main = plan.dinner.main.name if plan.dinner.main else "无"
            lines.append(f"- **晚餐**：{dinner_main}")
            lines.append("")

        return "\n".join(lines)

    def run(
        self, prefs: UserPrefs, save_output: bool = True, pantry_data=None,
        shopping_optimizer=None, budget_enforcer=None, enable_llm_proposal=None,
    ) -> Tuple[List[DayPlan], Dict[str, str]]:
        """
        执行菜单规划。

        参数:
            prefs: 用户偏好
            save_output: 是否保存文件到 output/ 目录

        返回:
            (day_plans, shopping_list): 生成的菜单计划和购物清单
        """
        from app.agents.menu_graph import run_menu_graph
        from skills.budget_enforcer import BudgetEnforcerSkill
        from skills.shopping_list_optimizer import ShoppingListOptimizer

        if shopping_optimizer is None:
            shopping_optimizer = ShoppingListOptimizer()
        if budget_enforcer is None:
            budget_enforcer = BudgetEnforcerSkill()

        return run_menu_graph(
            self,
            prefs,
            save_output=save_output,
            pantry_data=pantry_data,
            shopping_optimizer=shopping_optimizer,
            budget_enforcer=budget_enforcer,
            enable_llm_proposal=enable_llm_proposal,
        )

    def _persist_output(self, prefs: UserPrefs, plans: List[DayPlan], shopping: Dict[str, str]) -> None:
        md = self.render_markdown(prefs, plans)
        self.write_text.run(f"{self.output_dir}/meal_plan.md", md)
        self.write_json.run(f"{self.output_dir}/shopping_list.json", _shopping_payload(shopping))
        prefs_dict = {
            "people": prefs.people,
            "days": prefs.days,
            "budget": prefs.budget,
            "avoid": prefs.avoid,
            "cuisine": prefs.cuisine,
            "has_kitchen": prefs.has_kitchen,
            "dish_count": prefs.dish_count,
            "meat_count": prefs.meat_count,
            "vegetable_count": prefs.vegetable_count,
            "breakfast_style": prefs.breakfast_style,
            "lunch_style": prefs.lunch_style,
            "dinner_style": prefs.dinner_style,
            "health_goal": prefs.health_goal,
            "favorite_recipes": prefs.favorite_recipes,
            "recent_recipes": prefs.recent_recipes,
            "feedback_avoid_recipes": prefs.feedback_avoid_recipes,
            "clear_inventory_mode": prefs.clear_inventory_mode,
            "today_status": prefs.today_status,
        }
        self.write_json.run(f"{self.output_dir}/prefs.json", prefs_dict)
