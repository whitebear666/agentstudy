"""检查公开来源索引并输出技术建议差异，不填写人工审核栏。"""

import csv
import json
import re
from collections import Counter
from pathlib import Path

from scripts.score_tag_audit import FIELDS, _value

ROOT = Path(__file__).resolve().parents[1]


def source_index(markdown):
    index = {}
    for line in markdown.splitlines():
        match = re.match(r"^\| ([^|]+) \| \[[^]]+\]\((https?://[^ )]+)\) \| (.+) \|$", line)
        if not match:
            continue
        name, url, note = match.groups()
        if name in index:
            raise ValueError(f"重复来源：{name}")
        kind = "同源镜像" if "同源" in note else "公开变体参考"
        index[name] = {"url": url, "type": kind, "note": note}
    return index


def review_report(audit, suggestions, markdown):
    sources = source_index(markdown)
    names = [row["菜名"] for row in audit]
    if len(names) != len(set(names)) or names != [row["菜名"] for row in suggestions]:
        raise ValueError("抽检与建议的菜名或顺序不一致")
    expected = {name.removesuffix("的做法") for name in names}
    if set(sources) != expected:
        raise ValueError("来源索引与抽检样本不一致")
    differences = Counter()
    details = []
    columns = ["建议辣度", "建议餐次", "建议荤素", "建议角色", "建议难度"]
    for row, suggestion in zip(audit, suggestions):
        changed = []
        for (field, (automatic, _, kind)), column in zip(FIELDS.items(), columns):
            value = suggestion[column]
            if not value or value == "未知":
                continue
            if _value(row[automatic], kind) != _value(value, kind):
                differences[field] += 1
                changed.append(field)
        details.append({"name": row["菜名"], "source": sources[row["菜名"].removesuffix("的做法")], "different_fields": changed})
    return {"samples": len(audit), "source_types": dict(Counter(s["type"] for s in sources.values())),
            "suggestion_differences": dict(differences), "not_human_accuracy": True, "details": details}


def main():
    with (ROOT / "eval/tag_audit.csv").open(encoding="utf-8-sig", newline="") as stream:
        audit = list(csv.DictReader(stream))
    with (ROOT / "docs/technical_tag_review.csv").open(encoding="utf-8-sig", newline="") as stream:
        suggestions = list(csv.DictReader(stream))
    report = review_report(audit, suggestions, (ROOT / "docs/TECHNICAL_TAG_REVIEW.md").read_text(encoding="utf-8"))
    print(json.dumps({k: v for k, v in report.items() if k != "details"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
