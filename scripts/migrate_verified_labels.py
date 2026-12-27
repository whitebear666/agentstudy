"""核对历史输入指纹，迁移未变更的模型标签；默认仅报告。"""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from skills.recipe_quality import label_input_digest, validate_quality_tags
from scripts.llm_tag_recipes import SYSTEM


def migrate_labels(historical, current, checkpoint):
    encoded = json.dumps(historical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if hashlib.sha256(encoded.encode("utf-8")).hexdigest() != checkpoint.get("input_sha256"):
        raise ValueError("历史输入与检查点指纹不匹配")
    completed = checkpoint.get("completed")
    identity = checkpoint.get("label_identity")
    if (not isinstance(completed, dict) or not isinstance(identity, dict)
            or identity.get("schema_version") != 1
            or identity.get("contract_sha256") != hashlib.sha256(SYSTEM.encode("utf-8")).hexdigest()
            or not isinstance(identity.get("model"), dict) or not identity["model"].get("model")):
        raise ValueError("检查点缺少标注身份")
    by_name = {}
    for recipe in current:
        name = recipe.get("name")
        if name in by_name:
            raise ValueError("当前菜名重复，无法安全迁移")
        by_name[name] = recipe
    migrated = []
    for index, entry in completed.items():
        if (not index.isdigit() or str(int(index)) != index or int(index) >= len(historical)
                or not isinstance(entry, dict)):
            raise ValueError("检查点索引无效")
        original = historical[int(index)]
        digest = label_input_digest(original)
        if (entry.get("quality_tag_status") != "model" or label_input_digest(entry) != digest
                or entry.get("quality_input_sha256", digest) != digest):
            raise ValueError("检查点记录与历史输入不一致")
        tags = validate_quality_tags(entry.get("quality_tags"))
        target = by_name.get(original.get("name"))
        if target is None or label_input_digest(target) != digest:
            continue
        migrated.append({**target, "quality_tags": tags, "quality_tag_status": "model",
                         "quality_input_sha256": digest})
    return migrated


def build_seed_checkpoint(historical, current, checkpoint):
    """生成当前输入的续跑检查点；实际续跑仍须匹配模型和端点身份。"""
    migrated = migrate_labels(historical, current, checkpoint)
    indices = {recipe["name"]: str(i) for i, recipe in enumerate(current)}
    encoded = json.dumps(current, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "input_sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
        "label_identity": checkpoint["label_identity"],
        "completed": {indices[recipe["name"]]: recipe for recipe in migrated},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--historical", type=Path)
    source.add_argument("--historical-ref", help="从本地 Git 历史读取 data/recipes_tagged.json")
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="写入新的已验证标签子集，不覆盖已有文件")
    parser.add_argument("--seed-checkpoint", type=Path, help="写入新的续跑检查点，不覆盖已有文件")
    args = parser.parse_args()
    if args.historical_ref:
        if args.historical_ref.startswith("-"):
            parser.error("Git 引用不能以 - 开头")
        raw = subprocess.check_output(["git", "show", f"{args.historical_ref}:data/recipes_tagged.json"], cwd=ROOT)
        historical = json.loads(raw.decode("utf-8-sig"))
    else:
        historical = json.loads(args.historical.read_text(encoding="utf-8-sig"))
    current, checkpoint = (json.loads(p.read_text(encoding="utf-8-sig")) for p in (args.current, args.checkpoint))
    seed = build_seed_checkpoint(historical, current, checkpoint)
    migrated = list(seed["completed"].values())
    print(f"已核实 {len(migrated)} 条；检查点完成 {len(checkpoint['completed'])} 条")
    if args.output:
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(migrated, out, ensure_ascii=False, indent=2)
    if args.seed_checkpoint:
        with args.seed_checkpoint.open("x", encoding="utf-8") as out:
            json.dump(seed, out, ensure_ascii=False, indent=2)
        print("检查点保留历史模型身份；续跑前须使用相同模型和端点，不能混用不同模型。")


if __name__ == "__main__":
    main()
