"""核对原始菜谱中明确的批次人数和完整用量，默认仅报告。"""

import argparse
import json
import re
import zipfile
from pathlib import Path

from scripts.import_howtocook import (explicit_batch_ingredients, explicit_servings, guess_title,
                                      explicit_single_serving_batch, explicit_complete_batch, merge_complete_batch,
                                      merge_partial_batch, parse_steps_block, split_sections)


def repair_quantities(recipes, archive, *, candidates=None):
    sources = {}
    with zipfile.ZipFile(archive) as zipped:
        for path in zipped.namelist():
            if "/dishes/" not in path or not path.endswith(".md"):
                continue
            text = zipped.read(path).decode("utf-8")
            title = re.sub(r"的做法$", "", guess_title(text, Path(path).stem))
            sources.setdefault(title, []).append(text)
    changed = []
    for recipe in recipes:
        title = re.sub(r"的做法$", "", recipe.get("name", ""))
        matches = sources.get(title, [])
        if len(matches) != 1 or recipe.get("base_servings") is not None:
            continue
        servings = explicit_servings(matches[0])
        ingredients = explicit_batch_ingredients(matches[0])
        if not servings or not ingredients:
            complete = explicit_complete_batch(matches[0])
            if complete:
                count, values = complete
                merged = merge_complete_batch(recipe.get("ingredients", {}), values)
                source_steps = parse_steps_block(split_sections(matches[0]).get("steps", []))
                if merged and source_steps and source_steps == recipe.get("steps"):
                    servings, ingredients = count, merged
        if not servings or not ingredients:
            batch = explicit_single_serving_batch(matches[0])
            if batch:
                merged = merge_partial_batch(recipe.get("ingredients", {}), batch[1])
                source_steps = parse_steps_block(split_sections(matches[0]).get("steps", []))
                if merged and merged != recipe.get("ingredients") and source_steps and source_steps == recipe.get("steps"):
                    recipe["base_servings"] = batch[0]
                    recipe["base_servings_source"] = "source_partial"
                    recipe["ingredients"] = merged
                    changed.append(recipe["name"])
                    continue
                if candidates is not None:
                    candidates.append({"name": recipe["name"], "servings": batch[0],
                                       "partial_quantities": batch[1],
                                       "status": "needs_review"})
                # 部分计算段不能证明原始食材清单完整，不自动回填。
                continue
        if not servings or not ingredients:
            continue
        recipe["base_servings"] = servings
        recipe["base_servings_source"] = "source_explicit"
        recipe["ingredients"] = ingredients
        changed.append(recipe["name"])
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--recipes", type=Path, required=True)
    parser.add_argument("--replace-input", action="store_true")
    parser.add_argument("--review-output", type=Path, help="将部分解析候选写入新的审核文件")
    args = parser.parse_args()
    recipes = json.loads(args.recipes.read_text(encoding="utf-8"))
    candidates = []
    changed = repair_quantities(recipes, args.archive, candidates=candidates)
    print(f"可回填 {len(changed)}/{len(recipes)} 条：{', '.join(changed)}")
    print(f"需人工核对的部分解析候选：{len(candidates)}")
    if args.review_output:
        with args.review_output.open("x", encoding="utf-8") as output:
            json.dump(candidates, output, ensure_ascii=False, indent=2)
    if args.replace_input and changed:
        args.recipes.write_text(json.dumps(recipes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
