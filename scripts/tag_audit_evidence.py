"""为现有人工抽检 CSV 生成只读菜谱证据，不修改审核意见。"""

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render_evidence(rows, recipes):
    index = {}
    for recipe in recipes:
        index.setdefault(recipe.get("name"), []).append(recipe)
    lines = ["# 菜谱抽检证据", "", "仅供独立核对；请在原 CSV 的人工列填写结论。", ""]
    for number, row in enumerate(rows, 1):
        name = row.get("菜名", "")
        matches = index.get(name, [])
        lines += [f"## {number}. {name}", ""]
        if len(matches) != 1:
            lines += ["来源缺失或菜名不唯一，需人工定位原始菜谱。", ""]
            continue
        recipe = matches[0]
        lines += ["食材与原始用量：", ""]
        lines += [f"- {key}：{value}" for key, value in (recipe.get("ingredients") or {}).items()]
        lines += ["", "原始步骤：", ""]
        lines += [f"{i}. {step}" for i, step in enumerate(recipe.get("steps") or [], 1)]
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, default=ROOT / "eval/tag_audit.csv")
    parser.add_argument("--recipes", type=Path, default=ROOT / "data/recipes_tagged.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.audit.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    recipes = json.loads(args.recipes.read_text(encoding="utf-8"))
    evidence = render_evidence(rows, recipes)
    # 不覆盖已有文件，避免误删审核记录。
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(evidence)
    print(f"已导出 {len(rows)} 条证据：{args.output}")


if __name__ == "__main__":
    main()
