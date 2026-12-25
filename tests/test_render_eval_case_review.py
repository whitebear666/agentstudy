from __future__ import annotations

from pathlib import Path

import pytest

from scripts.render_eval_case_review import render_review, write_review


def test_review_renderer_includes_all_cases_without_running_them():
    source = Path(__file__).resolve().parents[1] / "eval" / "cases" / "core.yaml"

    markdown = render_review(source)

    assert markdown.startswith("# 阶段一评测用例审核清单")
    import yaml

    cases = yaml.safe_load(source.read_text(encoding="utf-8"))["cases"]
    assert f"共 {len(cases)} 条" in markdown
    assert "`taste-light-known-spicy-regression`" in markdown
    assert "水煮肉片" in markdown
    assert "`shopping-synonym-salt`" in markdown
    assert "canonical_salt_occurs_once" in markdown
    assert markdown.count("审核状态：待审核") == len(cases)


def test_review_renderer_rejects_duplicate_ids(tmp_path):
    source = tmp_path / "cases.yaml"
    source.write_text(
        "cases:\n  - id: duplicate\n    input: {}\n    must: []\n  - id: duplicate\n    input: {}\n    must: []\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="ID 缺失或重复"):
        render_review(source)


def test_regeneration_refuses_to_overwrite_human_review(tmp_path):
    output = tmp_path / "review.md"
    output.write_text("用户已填写：需修改", encoding="utf-8")

    with pytest.raises(FileExistsError, match="拒绝覆盖"):
        write_review(output, "重新生成的内容")

    assert output.read_text(encoding="utf-8") == "用户已填写：需修改"
    write_review(output, "重新生成的内容", force=True)
    assert output.read_text(encoding="utf-8") == "重新生成的内容"
