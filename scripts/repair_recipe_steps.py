"""从本地 HowToCook 压缩包核对并修复误导入的步骤；默认只报告。"""

import argparse
import json
import re
import zipfile
from pathlib import Path

from scripts.import_howtocook import guess_title, parse_steps_block, split_sections


def repair_steps(recipes, archive):
    """只处理标题唯一匹配且旧步骤来自原文简介的记录，不改食材或标签。"""
    sources = {}
    with zipfile.ZipFile(archive) as zipped:
        for path in zipped.namelist():
            if "/dishes/" not in path or not path.endswith(".md"):
                continue
            text = zipped.read(path).decode("utf-8")
            title = guess_title(text, Path(path).stem)
            sources.setdefault(title, []).append(text)
    changes = []
    for recipe in recipes:
        old = recipe.get("steps", [])
        matches = sources.get(recipe.get("name"), [])
        if len(matches) != 1:
            continue
        sections = split_sections(matches[0])
        intro = {line.strip() for line in matches[0].splitlines() if line.strip()}
        if not old or not all(s in intro for s in old):
            continue
        steps = parse_steps_block(sections.get("steps", []))
        if not steps:
            continue
        recipe["steps"] = steps
        changes.append(recipe["name"])
    return changes


def clean_step_images(recipes):
    """移除步骤中的 Markdown 图片，保留图片后面的说明。"""
    for recipe in recipes:
        cleaned = [re.sub(r"!\[[^\]]*\]\([^)]*\)", "", step).strip(" ；")
                   for step in recipe.get("steps", [])]
        recipe["steps"] = [step for step in cleaned if step]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--recipes", type=Path, required=True)
    parser.add_argument("--clean-images", action="store_true", help="同时移除步骤内的图片标记")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output", type=Path, help="写入新文件；不指定时仅报告")
    destination.add_argument("--replace-input", action="store_true", help="明确允许批量更新输入菜谱")
    args = parser.parse_args()
    recipes = json.loads(args.recipes.read_text(encoding="utf-8"))
    changes = repair_steps(recipes, args.archive)
    if args.clean_images:
        clean_step_images(recipes)
    print(f"可修复 {len(changes)}/{len(recipes)} 条")
    if args.output or args.replace_input:
        path = args.recipes if args.replace_input else args.output
        with path.open("w" if args.replace_input else "x", encoding="utf-8", newline="\n") as out:
            json.dump(recipes, out, ensure_ascii=False, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
