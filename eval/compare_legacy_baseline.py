"""比较旧基线与当前报告的共同用例，不修改旧基线。"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import yaml

from eval.run_eval import CASES, ROOT, cases_digest, rate


def compare(baseline, current, case_bytes):
    # 原始基线只保存了整个 YAML 的哈希；验证新增场景之前的完整前缀。
    normalized = case_bytes.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    marker = "  - id: context-cold-weather\n".encode()
    prefix = normalized.split(marker, 1)[0]
    if cases_digest(prefix) != baseline["cases_sha256"] or baseline["seed"] != current["seed"]:
        raise ValueError("原始用例或随机种子无法验证，拒绝比较")
    if current["cases_sha256"] != cases_digest(normalized):
        raise ValueError("当前报告与当前用例版本不一致")
    ids = [r["id"] for r in baseline["results"]]
    old_cases = yaml.safe_load(prefix)["cases"]
    if ids != [c["id"] for c in old_cases] or len(set(ids)) != len(ids):
        raise ValueError("基线用例 ID 不匹配")
    current_by_id = {r["id"]: r for r in current["results"]}
    if len(current_by_id) != len(current["results"]) or not set(ids) <= current_by_id.keys():
        raise ValueError("当前报告缺少用例或包含重复 ID")
    totals = defaultdict(lambda: [0, 0])
    for case_id in ids:
        for key, (num, den) in current_by_id[case_id]["counts"].items():
            totals[key][0] += num
            totals[key][1] += den
    lines = ["# 原始基线与当前版本对比", "", f"共同用例：{len(ids)}；种子：{baseline['seed']}。",
             "", "| 指标 | 基线分子/分母 | 当前分子/分母 | 基线比率 | 当前比率 |", "|---|---:|---:|---:|---:|"]
    for key, old in baseline["metrics"].items():
        if key not in totals:
            continue
        num, den = totals[key]
        lines.append(f"| {key} | {old['numerator']}/{old['denominator']} | {num}/{den} | {old['rate']} | {rate(num, den)} |")
    lines += ["", "注意：评测器在开发中修正过辣度未知、餐次和结构统计等口径；分母可能变化，不能把所有差值归因于算法。",
              "基线未记录的指标不补造；预算缺少完整价格与用量时不可评估。价格为模拟参考价。"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current", type=Path, help="当前完整本地评测 JSON")
    args = parser.parse_args()
    baseline = json.loads((ROOT / "eval/reports/baseline.json").read_text(encoding="utf-8"))
    current = json.loads(args.current.read_text(encoding="utf-8"))
    print(compare(baseline, current, CASES.read_bytes()), end="")
