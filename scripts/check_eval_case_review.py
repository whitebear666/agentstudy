"""只读核对人工评测审核表与 YAML 用例是否一致。"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
HEADING = re.compile(r"^##\s+\d+\.\s+`([^`]+)`\s*$")
STATUS = re.compile(r"^- 审核状态：(.+?)\s*$")
ALLOWED_STATUSES = {"通过", "需修改", "待审核"}


def check_review(case_ids: list[str], markdown: str) -> dict[str, Any]:
    expected = set(case_ids)
    if len(expected) != len(case_ids):
        raise ValueError("YAML 中存在重复用例 ID")

    entries: list[tuple[str, list[str]]] = []
    current_id: str | None = None
    current_statuses: list[str] = []
    for line in markdown.splitlines():
        heading = HEADING.match(line)
        if heading:
            if current_id is not None:
                entries.append((current_id, current_statuses))
            current_id = heading.group(1)
            current_statuses = []
        elif current_id is not None:
            status = STATUS.match(line)
            if status:
                current_statuses.append(status.group(1))
    if current_id is not None:
        entries.append((current_id, current_statuses))

    found = [case_id for case_id, _ in entries]
    if len(set(found)) != len(found):
        raise ValueError("审核清单中存在重复用例 ID")
    if set(found) != expected:
        missing = sorted(expected - set(found))
        extra = sorted(set(found) - expected)
        raise ValueError(f"审核清单与 YAML 用例不一致；缺少={missing}，多出={extra}")

    counts = {status: 0 for status in ALLOWED_STATUSES}
    for case_id, statuses in entries:
        if len(statuses) != 1 or statuses[0] not in ALLOWED_STATUSES:
            raise ValueError(f"用例 {case_id} 必须且只能有一个合法审核状态")
        counts[statuses[0]] += 1
    return {"cases": len(entries), **counts}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "eval" / "cases" / "core.yaml")
    parser.add_argument("--review", type=Path, default=ROOT / "docs" / "eval_case_review.md")
    parser.add_argument("--require-approved", action="store_true", help="要求全部用例标记为通过")
    args = parser.parse_args(argv)
    cases_path = args.cases if args.cases.is_absolute() else ROOT / args.cases
    review_path = args.review if args.review.is_absolute() else ROOT / args.review

    try:
        payload = yaml.safe_load(cases_path.read_text(encoding="utf-8"))
        cases = payload.get("cases") if isinstance(payload, dict) else None
        if not isinstance(cases, list) or any(not isinstance(case, dict) or not isinstance(case.get("id"), str) for case in cases):
            raise ValueError("YAML 必须包含带字符串 ID 的 cases 列表")
        report = check_review([case["id"] for case in cases], review_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"审核表检查失败：{exc}", file=sys.stderr)
        return 1

    print(
        f"审核表结构有效：共 {report['cases']} 条；通过 {report['通过']}，"
        f"需修改 {report['需修改']}，待审核 {report['待审核']}。"
    )
    if args.require_approved and (report["通过"] != report["cases"]):
        print("尚未满足全部审核通过条件；评测器和基线仍不得启用。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
