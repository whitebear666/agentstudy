from scripts.score_tag_audit import score_rows


def test_exported_time_columns_are_scored():
    report = score_rows([{"自动时间分钟": "25", "人工时间分钟": "35"}])
    assert report["reviewed_rows"] == 1
    assert report["metrics"]["cook_time_minutes"] == {
        "reviewed": 1, "invalid": 0, "mean_absolute_error": 10.0, "within_10_minutes": 1.0,
    }


def test_empty_human_audit_does_not_report_fake_accuracy():
    report = score_rows([{
        "自动辣度0-3": "2", "人工辣度0-3": "", "自动餐次": "lunch", "人工餐次": "",
        "自动时间(分钟)": "20", "人工时间(分钟)": "",
    }])

    assert report["status"] == "待人工审核"
    assert report["reviewed_fields"] == 0
    assert report["expected_fields"] == 6
    assert report["unreviewed_fields"] == 6
    assert report["metrics"]["spicy_level"] == {"reviewed": 0, "invalid": 0, "correct": 0, "accuracy": None}
    assert report["metrics"]["cook_time_minutes"]["mean_absolute_error"] is None


def test_scores_only_filled_fields_and_normalizes_multivalue_order():
    report = score_rows([
        {
            "自动辣度0-3": "2", "人工辣度0-3": "2",
            "自动餐次": "lunch, dinner", "人工餐次": "dinner, lunch",
            "自动荤素": "meat", "人工荤素": "vegetarian",
            "自动菜品角色": "main, side", "人工菜品角色": "main, side",
            "自动难度": "3", "人工难度": "3",
            "自动时间(分钟)": "30", "人工时间(分钟)": "42",
        },
        {"自动辣度0-3": "未知", "人工辣度0-3": "0"},
    ])

    assert report["status"] == "部分人工审核"
    assert report["reviewed_fields"] == 7
    assert report["expected_fields"] == 12
    assert report["unreviewed_fields"] == 5
    assert report["metrics"]["spicy_level"] == {"reviewed": 2, "invalid": 0, "correct": 1, "accuracy": 0.5}
    assert report["metrics"]["meal_types"]["accuracy"] == 1.0
    assert report["metrics"]["diet_type"]["accuracy"] == 0.0
    assert report["metrics"]["dish_role"]["accuracy"] == 1.0
    assert report["metrics"]["difficulty"]["accuracy"] == 1.0
    assert report["metrics"]["cook_time_minutes"] == {
        "reviewed": 1, "invalid": 0, "mean_absolute_error": 12.0, "within_10_minutes": 0.0,
    }


def test_invalid_human_values_are_reported_but_excluded_from_accuracy():
    report = score_rows([{
        "自动辣度0-3": "2", "人工辣度0-3": "辣",
        "自动餐次": "lunch", "人工餐次": "late-night",
        "自动荤素": "unknown", "人工荤素": "maybe",
        "自动难度": "2", "人工难度": "8",
        "自动时间(分钟)": "20", "人工时间(分钟)": "about 20 minutes",
    }])

    assert report["status"] == "需修正"
    assert report["invalid_fields"] == 5
    assert report["metrics"]["spicy_level"]["invalid"] == 1
    assert report["metrics"]["meal_types"]["invalid"] == 1
    assert report["metrics"]["diet_type"]["invalid"] == 1
    assert report["metrics"]["difficulty"]["invalid"] == 1
    assert report["metrics"]["cook_time_minutes"] == {
        "reviewed": 0, "invalid": 1, "mean_absolute_error": None, "within_10_minutes": None,
    }


def test_explicit_unknown_labels_are_valid_review_values():
    report = score_rows([{
        "自动辣度0-3": "未知", "人工辣度0-3": "未知",
        "自动荤素": "unknown", "人工荤素": "unknown",
    }])

    assert report["metrics"]["spicy_level"]["accuracy"] == 1.0
    assert report["metrics"]["diet_type"]["accuracy"] == 1.0


def test_model_supported_mixed_and_unknown_role_are_valid():
    report = score_rows([{
        "自动荤素": "mixed", "人工荤素": "mixed",
        "自动菜品角色": "unknown", "人工菜品角色": "unknown",
    }])
    assert report["metrics"]["diet_type"]["accuracy"] == 1.0
    assert report["metrics"]["dish_role"]["accuracy"] == 1.0
    assert report["invalid_fields"] == 0


def test_all_valid_fields_are_distinguished_from_partial_review():
    report = score_rows([{
        "自动辣度0-3": "2", "人工辣度0-3": "2",
        "自动餐次": "lunch", "人工餐次": "lunch",
        "自动荤素": "meat", "人工荤素": "meat",
        "自动菜品角色": "main", "人工菜品角色": "main",
        "自动难度": "3", "人工难度": "3",
        "自动时间(分钟)": "30", "人工时间(分钟)": "30",
    }])

    assert report["status"] == "所有评分字段已填写"
    assert report["unreviewed_fields"] == 0
