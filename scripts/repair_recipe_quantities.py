"""核对原始菜谱中明确的批次人数和完整用量，默认仅报告。"""

import argparse
import json
import zipfile
from pathlib import Path

from scripts.import_howtocook import explicit_batch_ingredients, explicit_servings, guess_title


def repair_quantities(recipes, archive):
    sources = {}
    with zipfile.ZipFile(archive) as zipped:
        for path in zipped.namelist():
            if "/dishes/" not in path or not path.endswith(".md"):
                continue
            text = zipped.read(path).decode("utf-8")
            sources.setdefault(guess_title(text, Path(path).stem), []).append(text)
    changed = []
    for recipe in recipes:
        matches = sources.get(recipe.get("name"), [])
        if len(matches) != 1 or recipe.get("base_servings") is not None:
            continue
        servings = explicit_servings(matches[0])
        ingredients = explicit_batch_ingredients(matches[0])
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
    args = parser.parse_args()
    recipes = json.loads(args.recipes.read_text(encoding="utf-8"))
    changed = repair_quantities(recipes, args.archive)
    print(f"可回填 {len(changed)}/{len(recipes)} 条：{', '.join(changed)}")
    if args.replace_input and changed:
        args.recipes.write_text(json.dumps(recipes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
