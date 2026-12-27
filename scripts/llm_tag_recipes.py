"""Use a configured chat model to add reviewable quality tags without replacing legacy tags."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from llm_qwen import QwenAPIError, get_qwen_client, safe_model_error_details, track_model_usage
from scripts.tag_recipes import infer_tags, load_json, save_json
from skills.recipe_quality import label_input_digest, validate_quality_tags
from tools import resolve_project_path


SYSTEM = """你是菜谱数据标注员。只根据菜名、食材和步骤返回一个JSON对象，不要猜测未知事实。
字段：spicy_level为0到3整数或null（未知）；meal_types为breakfast/lunch/dinner数组；
diet_type为meat/vegetarian/mixed/unknown；dish_role为main/side/staple/soup/snack/unknown数组。"""


def _validate_tags(value: Any) -> Dict[str, Any]:
    return validate_quality_tags(value)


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
            recipe["quality_input_sha256"] = label_input_digest(source)
        except Exception as exc:
            recipe["quality_tags"] = fallback_quality
            recipe["quality_tag_status"] = "rule_fallback"
            recipe["quality_tag_error"] = type(exc).__name__
            details = safe_model_error_details(exc)
            if "http_status" in details:
                recipe["quality_tag_http_status"] = details["http_status"]
                if "provider_code" in details:
                    recipe["quality_tag_provider_code"] = details["provider_code"]
            elif (cause := exc.__cause__ or exc.__context__) is not None:
                recipe["quality_tag_cause"] = type(cause).__name__
            if isinstance(exc, QwenAPIError) and "预算" in str(exc):
                budget_stopped = True
        tagged.append(recipe)
    return tagged


def _write_checkpoint(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def tag_with_checkpoint(recipes, client, checkpoint: Path, *, resume=False, limit=0, diagnostics=None, priority_names=()):
    """只复用同一输入中已成功的模型标注；失败项可在续跑时重试。"""
    fingerprint = hashlib.sha256(json.dumps(recipes, ensure_ascii=False, sort_keys=True,
                                           separators=(",", ":")).encode("utf-8")).hexdigest()
    # Bind resume to both the labeling contract and provider configuration, never the key.
    identity = {"contract_sha256": hashlib.sha256(SYSTEM.encode("utf-8")).hexdigest(),
                "schema_version": 1, "model": {
                    "model": getattr(client, "model", None),
                    "endpoint_sha256": hashlib.sha256(str(getattr(client, "base_url", "")).encode("utf-8")).hexdigest(),
                }}
    completed = {}
    if checkpoint.exists():
        if not resume:
            raise FileExistsError("检查点已存在，请使用 --resume 或选择新输出路径")
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        if (saved.get("input_sha256") != fingerprint or saved.get("label_identity") != identity
                or not isinstance(saved.get("completed"), dict)):
            raise ValueError("检查点与当前输入、模型或标注规范不匹配，请使用新输出路径")
        completed = saved["completed"]
        for index, item in completed.items():
            if (not index.isdigit() or not 0 <= int(index) < len(recipes) or not isinstance(item, dict)
                    or item.get("quality_tag_status") != "model"
                    or item.get("name") != recipes[int(index)].get("name")
                    or item.get("quality_input_sha256") != label_input_digest(recipes[int(index)])):
                raise ValueError("检查点记录无效")
            tags = _validate_tags(item.get("quality_tags"))
            completed[index] = {**recipes[int(index)], "quality_tags": tags, "quality_tag_status": "model",
                                "quality_input_sha256": label_input_digest(recipes[int(index)])}
    attempted = 0
    priority = set(priority_names)
    names = [recipe.get("name") for recipe in recipes]
    if priority - set(names) or any(names.count(name) != 1 for name in priority):
        raise ValueError("优先菜名不存在或在输入中不唯一")
    if not checkpoint.exists():
        # 即使首次调用失败，也保留身份信息供下次安全续跑。
        _write_checkpoint(checkpoint, {"input_sha256": fingerprint, "label_identity": identity,
                                       "completed": completed})
    # 检查点始终使用原始索引；优先顺序不改变输入指纹和输出顺序。
    order = sorted(range(len(recipes)), key=lambda i: names[i] not in priority)
    for index in order:
        recipe = recipes[index]
        if str(index) in completed:
            continue
        if limit and attempted >= limit:
            break
        result = tag_recipes([recipe], client)[0]
        attempted += 1
        if result["quality_tag_status"] != "model":
            # 失败不标记完成，保留检查点供下次续跑。
            if diagnostics is not None:
                diagnostics["error_type"] = result.get("quality_tag_error", "unknown")
                if "quality_tag_http_status" in result:
                    diagnostics["http_status"] = result["quality_tag_http_status"]
                if "quality_tag_provider_code" in result:
                    diagnostics["provider_code"] = result["quality_tag_provider_code"]
                if "quality_tag_cause" in result:
                    diagnostics["cause_type"] = result["quality_tag_cause"]
            break
        completed[str(index)] = result
        _write_checkpoint(checkpoint, {"input_sha256": fingerprint, "label_identity": identity, "completed": completed})
    return [completed.get(str(i), {**recipe, "quality_tag_status": "pending"})
            for i, recipe in enumerate(recipes)], attempted, len(completed)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=ROOT / "data" / "recipes_tagged.json")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "recipes_quality_tagged.json")
    parser.add_argument("--limit", type=int, default=0, help="0表示处理全部；建议先用小数字试跑")
    parser.add_argument("--resume", action="store_true", help="从同一输入的检查点继续")
    parser.add_argument("--priority-audit", type=Path, help="优先标注指定抽检 CSV 中的菜名")
    args = parser.parse_args()
    input_path = resolve_project_path(args.input)
    output_path = resolve_project_path(args.output)
    checkpoint = output_path.with_name(output_path.name + ".checkpoint.json")
    if args.limit < 0 or input_path in (output_path, checkpoint):
        raise SystemExit("限制不能为负，且输出不能覆盖输入")
    if output_path.exists() and not args.resume:
        raise SystemExit("输出已存在，请使用 --resume 或选择新路径")
    if output_path.exists() and args.resume and not checkpoint.exists():
        raise SystemExit("已有输出缺少对应检查点，拒绝覆盖")
    recipes = load_json(input_path)
    if not isinstance(recipes, list):
        raise SystemExit("输入必须为菜谱数组")
    priority_names = ()
    if args.priority_audit:
        with resolve_project_path(args.priority_audit).open(encoding="utf-8-sig", newline="") as stream:
            priority_names = [row["菜名"] for row in csv.DictReader(stream)]
    with track_model_usage() as usage:
        diagnostics = {}
        try:
            result, attempted, completed = tag_with_checkpoint(recipes, get_qwen_client(), checkpoint,
                                                              resume=args.resume, limit=args.limit, diagnostics=diagnostics,
                                                              priority_names=priority_names)
        except (ValueError, FileExistsError) as exc:
            raise SystemExit(str(exc)) from exc
    _write_checkpoint(output_path, result)
    print(json.dumps({"attempted": attempted, "completed": completed, "total": len(recipes),
                      "output": str(output_path), "diagnostics": diagnostics,
                      "model_usage": usage.summary()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
