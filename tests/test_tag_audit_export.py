import csv
from pathlib import Path

import pytest

from scripts.export_tag_audit import _spicy_level, export_audit, export_audit_markdown, select_audit_cases
from tools import resolve_project_path


def test_existing_review_csv_is_protected(tmp_path):
    path = tmp_path / "audit.csv"
    path.write_text("人工意见", encoding="utf-8")
    with pytest.raises(FileExistsError):
        export_audit([], path)
    assert path.read_text(encoding="utf-8") == "人工意见"
    export_audit([], path, force=True)


def test_relative_project_paths_ignore_terminal_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert resolve_project_path("eval/reports/result.json") == Path(__file__).resolve().parents[1] / "eval" / "reports" / "result.json"


def test_audit_sampling_is_reproducible_and_leaves_review_fields_blank(tmp_path):
    recipes = [
        {"name": f"菜{i:02}", "tags": {"method": ["炒"]}, "steps": ["切好后炒熟"]}
        for i in range(60)
    ]
    assert [item["name"] for item in select_audit_cases(recipes)] == [
        item["name"] for item in select_audit_cases(recipes)
    ]
    output = tmp_path / "audit.csv"
    assert export_audit(recipes, output) == 50
    with output.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 50
    assert all(row["自动难度"] and row["自动时间分钟"] for row in rows)
    assert all(row["人工难度"] == "" and row["审核备注"] == "" for row in rows)


def test_audit_export_uses_model_quality_tags_and_markdown_keeps_review_cells_blank(tmp_path):
    recipes = [{
        "name": f"菜{i:02}", "tags": {"method": ["炒"]}, "steps": ["炒熟"],
        "quality_tags": {"spicy_level": 2, "meal_types": ["lunch"], "diet_type": "meat", "dish_role": ["main"]},
        "quality_tag_status": "model",
    } for i in range(2)]
    csv_path = tmp_path / "audit.csv"
    md_path = tmp_path / "label_audit.md"
    export_audit(recipes, csv_path, count=2)
    export_audit_markdown(recipes, md_path, count=2)
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["自动辣度0-3"] == "2"
    assert rows[0]["自动餐次"] == "lunch"
    assert rows[0]["人工辣度0-3"] == ""
    markdown = md_path.read_text(encoding="utf-8")
    assert "自动辣度" in markdown and "人工辣度" in markdown
    assert "model" in markdown and "lunch" in markdown
    assert "自动难度" in markdown and "人工难度" in markdown
    assert "自动时间(分钟)" in markdown and "人工时间(分钟)" in markdown
    table_row = next(line for line in markdown.splitlines() if line.startswith("| 菜00 |"))
    assert "|  |" in table_row
    assert "| 2 |" in table_row


def test_legacy_spicy_values_are_normalized_to_numeric_scale():
    assert [_spicy_level({"spicy": value}) for value in ("none", "mild", "medium", "hot", "unknown")] == [
        0, 1, 2, 3, "未知",
    ]
    assert _spicy_level({"spicy_level": 4, "spicy": "unknown"}) == "未知"


def test_markdown_audit_refresh_preserves_research_notes(tmp_path):
    output = tmp_path / "label_audit.md"
    output.write_text(
        "# 菜谱标签人工抽查表\n\n## 联网核查建议\n\n保留这段人工整理的来源说明。\n\n"
        "| 菜名 | 来源 | 自动辣度 | 人工辣度 | 旧表格 |\n|---|---|---|---|---|\n| 旧菜 | 规则 | 未知 |  |  |\n",
        encoding="utf-8",
    )

    export_audit_markdown([{"name": "新菜", "tags": {"method": ["炒"]}, "steps": ["炒熟"]}], output, count=1)

    markdown = output.read_text(encoding="utf-8")
    assert "保留这段人工整理的来源说明。" in markdown
    assert "旧菜" not in markdown
    assert "自动时间(分钟)" in markdown
    assert "人工时间(分钟)" in markdown
    assert "| 新菜 |" in markdown
