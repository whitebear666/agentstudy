from scripts.score_tag_audit import score_rows


def test_empty_human_audit_does_not_report_fake_accuracy():
    report = score_rows([{
        "自动辣度0-3": "2", "人工辣度0-3": "", "自动餐次": "lunch", "人工餐次": "",
        "自动时间(分钟)": "20", "人工时间(分钟)": "",
    }])

    assert report["status"] == "待人工审核"
    assert report["metrics"]["spicy_level"] == {"reviewed": 0, "correct": 0, "accuracy": None}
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

    assert report["status"] == "已评分"
    assert report["metrics"]["spicy_level"] == {"reviewed": 2, "correct": 1, "accuracy": 0.5}
    assert report["metrics"]["meal_types"]["accuracy"] == 1.0
    assert report["metrics"]["diet_type"]["accuracy"] == 0.0
    assert report["metrics"]["dish_role"]["accuracy"] == 1.0
    assert report["metrics"]["difficulty"]["accuracy"] == 1.0
    assert report["metrics"]["cook_time_minutes"] == {
        "reviewed": 1, "mean_absolute_error": 12.0, "within_10_minutes": 0.0,
    }
