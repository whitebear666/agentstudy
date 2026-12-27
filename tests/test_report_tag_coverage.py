from scripts.report_tag_coverage import coverage
from skills.recipe_quality import label_input_digest


def test_coverage_separates_unknown_invalid_and_pending_labels():
    recipes = [
        {"name": "甲", "quality_tag_status": "model", "quality_tags": {
            "spicy_level": None, "meal_types": [], "diet_type": "unknown", "dish_role": ["unknown"]}},
        {"name": "乙", "quality_tag_status": "model", "quality_tags": {"spicy_level": 9}},
        {"name": "丙", "quality_tag_status": "pending"},
        {"name": "丁", "quality_tag_status": "model", "quality_input_sha256": "old"},
    ]
    for recipe in recipes[:2]:
        recipe["quality_input_sha256"] = label_input_digest(recipe)
    result = coverage(recipes, ["甲", "乙", "丙"])
    assert result["valid_model"] == result["invalid_model"] == result["pending_or_fallback"] == 1
    assert result["known_spice"] == result["known_meals"] == result["known_diet"] == result["known_roles"] == 0
    assert result["audit_matched"] == 1
    assert result["stale_or_unverified"] == 1
