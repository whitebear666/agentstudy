"""Use a configured chat model to add reviewable quality tags without replacing legacy tags."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from llm_qwen import QwenAPIError, get_qwen_client, track_model_usage
from scripts.tag_recipes import infer_tags, load_json, save_json
from tools import resolve_project_path


SYSTEM = """你是菜谱数据标注员。只根据菜名、食材和步骤返回一个JSON对象，不要猜测未知事实。
字段：spicy_level为0到3整数或null（未知）；meal_types为breakfast/lunch/dinner数组；
diet_type为meat/vegetarian/mixed/unknown；dish_role为main/side/staple/soup/snack/unknown数组。"""


def _validate_tags(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("模型输出必须是对象")
    level = value.get("spicy_level")
    meals, roles = value.get("meal_types"), value.get("dish_role")
    diet = value.get("diet_type")
    if level is not None and (type(level) is not int or not 0 <= level <= 3):
        raise ValueError("辣度必须为0到3整数或null")
    if not isinstance(meals, list) or any(x not in {"breakfast", "lunch", "dinner"} for x in meals):
        raise ValueError("餐次标签无效")
    if diet not in {"meat", "vegetarian", "mixed", "unknown"}:
        raise ValueError("荤素标签无效")
    if not isinstance(roles, list) or any(x not in {"main", "side", "staple", "soup", "snack", "unknown"} for x in roles):
        raise ValueError("菜品角色无效")
    return {"spicy_level": level, "meal_types": sorted(set(meals)), "diet_type": diet, "dish_role": sorted(set(roles))}


def tag_recipes(recipes: List[Dict[str, Any]], client: Any) -> List[Dict[str, Any]]:
    tagged = []
    budget_stopped = False
    for source in recipes:
        recipe = dict(source)
        fallback = infer_tags(recipe.get("name", ""), recipe.get("ingredients", {}), recipe.get("steps", []))
        spicy_map = {"none": 0, "mild": 1, "medium": 2, "hot": 3}
        fallback_quality = {
            "spicy_level": spicy_map.get(fallback.get("spicy", "unknown")),
            "meal_types": fallback.get("meal_type", []),
            "diet_type": "unknown",
            "dish_role": ["soup"] if fallback.get("is_soup") else ["unknown"],
        }
        prompt = json.dumps({key: recipe.get(key) for key in ("name", "ingredients", "steps")}, ensure_ascii=False)
        try:
            if budget_stopped:
                raise QwenAPIError("本批次已达到模型预算")
            raw = client.generate(prompt, system=SYSTEM, temperature=0, response_format={"type": "json_object"})
            recipe["quality_tags"] = _validate_tags(json.loads(raw))
            recipe["quality_tag_status"] = "model"
        except Exception as exc:
            recipe["quality_tags"] = fallback_quality
            recipe["quality_tag_status"] = "rule_fallback"
            recipe["quality_tag_error"] = type(exc).__name__
            if isinstance(exc, QwenAPIError) and "预算" in str(exc):
                budget_stopped = True
        tagged.append(recipe)
    return tagged


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=ROOT / "data" / "recipes_tagged.json")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "recipes_quality_tagged.json")
    parser.add_argument("--limit", type=int, default=0, help="0表示处理全部；建议先用小数字试跑")
    args = parser.parse_args()
    input_path = resolve_project_path(args.input)
    output_path = resolve_project_path(args.output)
    recipes = load_json(input_path)
    if not isinstance(recipes, list):
        raise SystemExit("输入必须为菜谱数组")
    selected = recipes[:args.limit] if args.limit > 0 else recipes
    with track_model_usage() as usage:
        result = tag_recipes(selected, get_qwen_client())
    save_json(output_path, result + recipes[len(selected):])
    print(json.dumps({"tagged": len(result), "output": str(output_path), "model_usage": usage.summary()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
