"""将评测用例 YAML 渲染成只读、适合人工审核的 Markdown 清单。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _inline(value: Any) -> str:
    serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    escaped = serialized.replace("|", "\\|")
    return f"`{escaped}`"


def render_review(cases_path: Path) -> str:
    payload = yaml.safe_load(cases_path.read_text(encoding="utf-8"))
    cases = payload.get("cases") if isinstance(payload, dict) else None
    if not isinstance(cases, list):
        raise ValueError("评测文件必须包含 cases 列表")

    seen: set[str] = set()
    sections = [
        "# 阶段一评测用例审核清单",
        "",
        f"共 {len(cases)} 条。请逐条检查输入是否符合实际、约束是否可客观判断、特殊 fixture 是否确实能复现目标问题。",
        "此文件只展示定义，不会运行菜单生成或评测。请在每条下将审核状态改为 `通过` 或 `需修改`，并记录修改意见。",
        "",
    ]
    for index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            raise ValueError(f"第 {index} 条用例不是映射")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise ValueError(f"第 {index} 条用例 ID 缺失或重复：{case_id!r}")
        seen.add(case_id)
        must = case.get("must")
        if not isinstance(case.get("input"), dict) or not isinstance(must, list):
            raise ValueError(f"用例 {case_id} 缺少 input 或 must 列表")
        sections.extend([
            f"## {index}. `{case_id}`",
            "",
            f"- 输入：{_inline(case['input'])}",
        ])
        for label, key in (("库存", "pantry"), ("固定数据", "fixture")):
            if key in case:
                sections.append(f"- {label}：{_inline(case[key])}")
        sections.extend([
            f"- 必须满足：{_inline(must)}",
            "- 审核状态：待审核",
            "- 修改意见：",
            "",
        ])
    return "\n".join(sections)


def write_review(output_path: Path, content: str, force: bool = False) -> None:
    if output_path.is_file() and output_path.read_text(encoding="utf-8") != content and not force:
        raise FileExistsError("审核清单含有改动；为保留审核意见已拒绝覆盖。确认丢弃后可使用 --force")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "eval" / "cases" / "core.yaml")
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "eval_case_review.md")
    parser.add_argument("--force", action="store_true", help="明确丢弃现有审核意见并重新生成")
    args = parser.parse_args()
    input_path = args.input if args.input.is_absolute() else ROOT / args.input
    output_path = args.output if args.output.is_absolute() else ROOT / args.output
    write_review(output_path, render_review(input_path), force=args.force)
    print(f"已生成 {output_path}")


if __name__ == "__main__":
    main()
