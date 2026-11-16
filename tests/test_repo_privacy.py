from pathlib import Path

from scripts.check_repo_privacy import is_private_path, secret_line_numbers


def test_private_repository_paths_are_detected():
    for path in (
        ".env",
        ".qwen.env",
        "frontend/.env.production",
        "data/pantry.json",
        "data/custom_recipes.json",
        "data/user_12/custom_recipes.json",
        "output/user_12/meal_plan.md",
        "instance/meal_agent.db",
        "certs/service.pem",
    ):
        assert is_private_path(path), path


def test_public_templates_and_application_data_remain_allowed():
    for path in (
        ".env.example",
        "frontend/.env.example",
        "data/recipes.json",
        "data/nutrition_db.json",
        "scripts/check_repo_privacy.py",
    ):
        assert not is_private_path(path), path


def test_secret_scan_detects_credentials_but_allows_placeholders():
    content = "\n".join((
        "QWEN_API_KEY=YOUR_API_KEY_HERE",
        "AI_API_KEY=" + "sk-" + "0123456789abcdefghijklmn",
        '"api_key": "REPLACE_ME"',
    ))
    assert secret_line_numbers(content) == [2]


def test_secret_scanner_does_not_flag_its_own_source_or_tests():
    root = Path(__file__).resolve().parents[1]
    for path in (root / "scripts" / "check_repo_privacy.py", Path(__file__)):
        assert secret_line_numbers(path.read_text(encoding="utf-8")) == []
