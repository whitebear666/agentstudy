from __future__ import annotations

import pytest

from scripts.check_eval_case_review import check_review


def _review(*rows):
    sections = ["# Review"]
    for index, case_id, status in rows:
        sections.extend([f"## {index}. `{case_id}`", f"- 审核状态：{status}"])
    return "\n".join(sections)


def test_review_checker_counts_valid_statuses():
    report = check_review(
        ["case-a", "case-b", "case-c"],
        _review((1, "case-a", "通过"), (2, "case-b", "需修改"), (3, "case-c", "待审核")),
    )

    assert report == {"cases": 3, "通过": 1, "需修改": 1, "待审核": 1}


@pytest.mark.parametrize("markdown", [
    _review((1, "case-a", "通过")),
    _review((1, "case-a", "通过"), (2, "case-b", "待审核"), (3, "case-b", "通过")),
    _review((1, "case-a", "批准"), (2, "case-b", "通过")),
    "## 1. `case-a`\n- 审核状态：通过\n- 审核状态：待审核",
])
def test_review_checker_rejects_missing_duplicate_or_invalid_entries(markdown):
    with pytest.raises(ValueError):
        check_review(["case-a", "case-b"], markdown)


def test_current_review_artifact_matches_all_yaml_cases():
    import scripts.check_eval_case_review as checker

    assert checker.main([]) == 0
    assert checker.main(["--require-approved"]) == 0
