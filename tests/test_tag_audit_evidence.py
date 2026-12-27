from scripts.tag_audit_evidence import render_evidence


def test_evidence_preserves_source_and_marks_ambiguous_names():
    recipes = [{"name": "白菜汤", "ingredients": {"白菜": "适量"}, "steps": ["洗菜", "煮汤"]},
               {"name": "重复"}, {"name": "重复"}]
    result = render_evidence([{"菜名": "白菜汤"}, {"菜名": "重复"}, {"菜名": "缺失"}], recipes)
    assert "白菜：适量" in result and "2. 煮汤" in result
    assert result.count("来源缺失或菜名不唯一") == 2
