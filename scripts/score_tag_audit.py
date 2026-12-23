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
        reviewed = [(_value(row.get(automatic, ""), kind), _value(row.get(manual, ""), kind)) for row in rows]
        reviewed = [(auto, human) for auto, human in reviewed if human is not None]
        correct = sum(auto is not None and auto == human for auto, human in reviewed)
        metrics[name] = {
            "reviewed": len(reviewed),
            "correct": correct,
            "accuracy": round(correct / len(reviewed), 4) if reviewed else None,
        }

    times = []
    for row in rows:
        human = _value(row.get("人工时间(分钟)", ""), "scalar")
        auto = _value(row.get("自动时间(分钟)", ""), "scalar")
        if isinstance(human, int) and isinstance(auto, int):
            times.append(abs(human - auto))
    metrics["cook_time_minutes"] = {
        "reviewed": len(times),
        "mean_absolute_error": round(sum(times) / len(times), 2) if times else None,
        "within_10_minutes": round(sum(error <= 10 for error in times) / len(times), 4) if times else None,
    }
    return {
        "rows": len(rows),
        "reviewed_rows": sum(any((row.get(column) or "").strip() for column in (
            "人工辣度0-3", "人工餐次", "人工荤素", "人工菜品角色", "人工难度", "人工时间(分钟)",
        )) for row in rows),
        "metrics": metrics,
        "status": "待人工审核" if not any(item["reviewed"] for item in metrics.values()) else "已评分",
    }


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
