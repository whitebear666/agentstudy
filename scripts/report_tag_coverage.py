"""只读统计模型标签覆盖率，不调用模型或写入审核表。"""

import argparse
import csv
import json
from pathlib import Path

from skills.recipe_quality import label_input_digest, validate_quality_tags

ROOT = Path(__file__).resolve().parents[1]


def coverage(recipes, audit_names=()):
    counts = {"total": len(recipes), "valid_model": 0, "invalid_model": 0, "stale_or_unverified": 0, "pending_or_fallback": 0,
              "known_spice": 0, "known_meals": 0, "known_diet": 0, "known_roles": 0,
              "audit_matched": 0, "audit_total": len(audit_names)}
    matched = set()
    for recipe in recipes:
        if recipe.get("quality_tag_status") != "model":
            counts["pending_or_fallback"] += 1
            continue
        if recipe.get("quality_input_sha256") != label_input_digest(recipe):
            counts["stale_or_unverified"] += 1
            continue
        try:
            tags = validate_quality_tags(recipe.get("quality_tags"))
        except ValueError:
            counts["invalid_model"] += 1
            continue
        counts["valid_model"] += 1
        counts["known_spice"] += tags["spicy_level"] is not None
        counts["known_meals"] += bool(tags["meal_types"])
        counts["known_diet"] += tags["diet_type"] != "unknown"
        counts["known_roles"] += any(role != "unknown" for role in tags["dish_role"])
        matched.add(recipe.get("name"))
    counts["audit_matched"] = sum(name in matched for name in audit_names)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipes", type=Path)
    parser.add_argument("--audit", type=Path, default=ROOT / "eval/tag_audit.csv")
    args = parser.parse_args()
    recipes = json.loads(args.recipes.read_text(encoding="utf-8-sig"))
    with args.audit.open(encoding="utf-8-sig", newline="") as stream:
        names = [row["菜名"] for row in csv.DictReader(stream)]
    print(json.dumps(coverage(recipes, names), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
