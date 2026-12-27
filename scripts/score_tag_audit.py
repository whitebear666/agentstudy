"""汇总人工完成的菜谱标签抽查结果；不会修改输入文件。"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

FIELDS = {
    "spicy_level": ("自动辣度0-3", "人工辣度0-3", "scalar"),
    "meal_types": ("自动餐次", "人工餐次", "set"),
    "diet_type": ("自动荤素", "人工荤素", "scalar"),
    "dish_role": ("自动菜品角色", "人工菜品角色", "set"),
    "difficulty": ("自动难度", "人工难度", "scalar"),
}
ENUMS = {
    "spicy_level": {"未知"},
    "diet_type": {"meat", "vegetarian", "mixed", "unknown"},
    "meal_types": {"breakfast", "lunch", "dinner", "snack"},
    "dish_role": {"main", "side", "staple", "soup", "snack", "unknown"},
}


def _valid_manual(raw: str, name: str, kind: str) -> tuple[Any, bool]:
    value = _value(raw, kind)
    if value is None:
        return None, False
    if name == "spicy_level":
        return (value, False) if value == "未知" or (isinstance(value, int) and 0 <= value <= 3) else (None, True)
    if name in {"difficulty", "cook_time_minutes"}:
        upper = 5 if name == "difficulty" else float("inf")
        return (value, False) if isinstance(value, int) and 1 <= value <= upper else (None, True)
    if kind == "set":
        allowed = ENUMS[name]
        return (value, False) if value and value <= allowed else (None, True)
    allowed = ENUMS.get(name)
    return (value, False) if allowed is None or value in allowed else (None, True)


def _value(raw: str, kind: str) -> Any:
    value = (raw or "").strip()
    if not value:
        return None
    if kind == "set":
        return frozenset(part.strip() for part in value.split(",") if part.strip())
    if kind == "scalar":
        try:
            return int(value)
        except ValueError:
            return value.casefold()
    return value


def score_rows(rows: list[dict[str, str]]) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    for name, (automatic, manual, kind) in FIELDS.items():
        reviewed = []
        invalid = 0
        for row in rows:
            human, bad = _valid_manual(row.get(manual, ""), name, kind)
            invalid += bad
            if human is not None:
                reviewed.append((_value(row.get(automatic, ""), kind), human))
        correct = sum(auto is not None and auto == human for auto, human in reviewed)
        metrics[name] = {
            "reviewed": len(reviewed),
            "invalid": invalid,
            "correct": correct,
            "accuracy": round(correct / len(reviewed), 4) if reviewed else None,
        }

    times = []
    invalid_times = 0
    for row in rows:
        human, bad = _valid_manual(_time_cell(row, "人工"), "cook_time_minutes", "scalar")
        auto = _value(_time_cell(row, "自动"), "scalar")
        invalid_times += bad
        if isinstance(human, int) and isinstance(auto, int):
            times.append(abs(human - auto))
    metrics["cook_time_minutes"] = {
        "reviewed": len(times),
        "invalid": invalid_times,
        "mean_absolute_error": round(sum(times) / len(times), 2) if times else None,
        "within_10_minutes": round(sum(error <= 10 for error in times) / len(times), 4) if times else None,
    }
    reviewed_fields = sum(item["reviewed"] for item in metrics.values())
    invalid_fields = sum(item["invalid"] for item in metrics.values())
    expected_fields = len(rows) * len(metrics)
    if invalid_fields:
        status = "需修正"
    elif reviewed_fields == 0:
        status = "待人工审核"
    elif reviewed_fields < expected_fields:
        status = "部分人工审核"
    else:
        status = "所有评分字段已填写"

    return {
        "rows": len(rows),
        "reviewed_fields": reviewed_fields,
        "expected_fields": expected_fields,
        "unreviewed_fields": expected_fields - reviewed_fields,
        "invalid_fields": invalid_fields,
        "reviewed_rows": sum(bool(_time_cell(row, "人工").strip()) or any(
            (row.get(column) or "").strip() for column in (
                "人工辣度0-3", "人工餐次", "人工荤素", "人工菜品角色", "人工难度",
            )) for row in rows),
        "metrics": metrics,
        "status": status,
    }


def _time_cell(row: dict[str, str], prefix: str) -> str:
    # CSV 导出使用中文单位括号，旧表使用半角括号。
    return (row.get(f"{prefix}时间分钟") or row.get(f"{prefix}时间(分钟)") or "")


def main() -> None:
    parser = argparse.ArgumentParser(description="只读汇总人工标签抽查准确率")
    parser.add_argument("--input", type=Path, default=ROOT / "eval" / "tag_audit.csv")
    args = parser.parse_args()
    input_path = args.input if args.input.is_absolute() else ROOT / args.input
    with input_path.open(encoding="utf-8-sig", newline="") as stream:
        report = score_rows(list(csv.DictReader(stream)))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
