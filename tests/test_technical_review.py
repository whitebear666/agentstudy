import csv
from pathlib import Path

import pytest

from scripts.check_technical_review import review_report, source_index
from scripts.technical_tag_review import REVIEWS

ROOT = Path(__file__).resolve().parents[1]


def test_real_review_covers_fixed_sample_without_signoff():
    with (ROOT / "eval/tag_audit.csv").open(encoding="utf-8-sig", newline="") as stream:
        audit = list(csv.DictReader(stream))
    with (ROOT / "docs/technical_tag_review.csv").open(encoding="utf-8-sig", newline="") as stream:
        suggestions = list(csv.DictReader(stream))
    import copy
    original = copy.deepcopy(audit)
    report = review_report(audit, suggestions, (ROOT / "docs/TECHNICAL_TAG_REVIEW.md").read_text(encoding="utf-8"))
    assert report["samples"] == len(REVIEWS) == 50
    assert sum(report["source_types"].values()) == 50
    assert report["not_human_accuracy"]
    assert audit == original


def test_duplicate_sources_are_rejected():
    line = "| 菜 | [来源](https://example.com/) | 同源镜像 |"
    with pytest.raises(ValueError, match="重复来源"):
        source_index(line + "\n" + line)
