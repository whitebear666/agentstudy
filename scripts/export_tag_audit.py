"""导出可复现的菜谱标签人工抽查表。

作用：从已打标签菜谱中固定种子抽样，输出自动标签与留空的人工复核列。
关联模块：scripts/tag_recipes.py 生成输入数据；人工审核者填写复核列。
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from skills.cooking_profile import build_recipe_meta
from tools import resolve_project_path


def _spicy_level(tags: Dict[str, Any]) -> int | str:
    value = tags.get("spicy_level")
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 3:
        return value
    if "spicy_level" in tags:
        return "未知"
    legacy = {"none": 0, "mild": 1, "medium": 2, "hot": 3}
    return legacy.get(tags.get("spicy"), "未知")


def select_audit_cases(recipes: List[Dict[str, Any]], count: int = 50, seed: int = 20261222):
    candidates = [recipe for recipe in recipes if isinstance(recipe.get("quality_tags", recipe.get("tags")), dict)]
    selected = random.Random(seed).sample(candidates, min(count, len(candidates)))
    return sorted(selected, key=lambda recipe: str(recipe.get("name", "")))


def export_audit(recipes: List[Dict[str, Any]], output: Path, count: int = 50, seed: int = 20261222, force: bool = False):
    rows = select_audit_cases(recipes, count, seed)
    if output.exists() and output.stat().st_size and not force:
        raise FileExistsError(f"审核文件已存在，拒绝覆盖：{output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    columns = ["菜名", "标签来源", "自动辣度0-3", "自动餐次", "自动荤素", "自动菜品角色", "自动难度", "自动时间分钟", "时间来源", "自动做法", "人工辣度0-3", "人工餐次", "人工荤素", "人工菜品角色", "人工难度", "人工时间分钟", "审核备注"]
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for recipe in rows:
            tags = recipe.get("quality_tags") or recipe.get("tags", {})
            meta = build_recipe_meta(recipe["name"], recipe.get("steps", []), recipe.get("tags", {}))
            writer.writerow({
                "菜名": recipe.get("name", ""),
                "标签来源": recipe.get("quality_tag_status", "规则标签"),
                "自动辣度0-3": _spicy_level(tags),
                "自动餐次": ", ".join(tags.get("meal_types", tags.get("meal_type", []))),
                "自动荤素": tags.get("diet_type", "unknown"),
                "自动菜品角色": ", ".join(tags.get("dish_role", ["unknown"])),
                "自动难度": meta.difficulty,
                "自动时间分钟": meta.cook_time_minutes,
                "时间来源": meta.time_source,
                "自动做法": ", ".join(recipe.get("tags", {}).get("method", [])),
            })
    return len(rows)


def export_audit_markdown(recipes: List[Dict[str, Any]], output: Path, count: int = 50, seed: int = 20261222):
    rows = select_audit_cases(recipes, count, seed)
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = "# 菜谱标签人工抽查表\n\n请填写人工列；不要根据自动标签直接复制。标签准确率需待审核完成后再计算。\n\n"
    old_table_header = "| 菜名 | 来源 | 自动辣度"
    if output.exists():
        existing = output.read_text(encoding="utf-8")
        if old_table_header in existing:
            prefix = existing.split(old_table_header, 1)[0].rstrip() + "\n\n"
    lines = prefix.rstrip().splitlines() + [
        "| 菜名 | 来源 | 自动辣度 | 人工辣度 | 自动餐次 | 人工餐次 | 自动荤素 | 人工荤素 | 自动角色 | 人工角色 | 自动难度 | 人工难度 | 自动时间(分钟) | 人工时间(分钟) | 时间来源 | 审核备注 |",
        "|---|---|---:|---:|---|---|---|---|---|---|---:|---:|---:|---:|---|---|",
    ]
    for recipe in rows:
        tags = recipe.get("quality_tags") or recipe.get("tags", {})
        meta = build_recipe_meta(recipe["name"], recipe.get("steps", []), recipe.get("tags", {}))
        fields = [
            recipe.get("name", ""), recipe.get("quality_tag_status", "规则标签"),
            _spicy_level(tags), "",
            ", ".join(tags.get("meal_types", tags.get("meal_type", []))), "",
            tags.get("diet_type", "unknown"), "",
            ", ".join(tags.get("dish_role", ["unknown"])), "",
            meta.difficulty, "", meta.cook_time_minutes, "", meta.time_source, "",
        ]
        lines.append("| " + " | ".join(str(value).replace("|", "\\|").replace("\n", " ") for value in fields) + " |")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description="导出菜谱标签人工抽查表")
    parser.add_argument("--input", type=Path, default=ROOT / "data" / "recipes_tagged.json")
    parser.add_argument("--output", type=Path, default=ROOT / "eval" / "tag_audit.csv")
    parser.add_argument("--markdown", type=Path, default=ROOT / "docs" / "label_audit.md")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--force", action="store_true", help="明确允许覆盖已有抽查 CSV 和 Markdown")
    args = parser.parse_args()
    input_path = resolve_project_path(args.input)
    output_path = resolve_project_path(args.output)
    markdown_path = resolve_project_path(args.markdown)
    if not args.force and any(p.exists() and p.stat().st_size for p in (output_path, markdown_path)):
        parser.error("审核文件已存在；为保护人工意见，请使用新路径或显式指定 --force")
    recipes = json.loads(input_path.read_text(encoding="utf-8"))
    print(f"已导出 {export_audit(recipes, output_path, args.count, args.seed, args.force)} 条抽查记录：{output_path}")
    export_audit_markdown(recipes, markdown_path, args.count, args.seed)


if __name__ == "__main__":
    main()
