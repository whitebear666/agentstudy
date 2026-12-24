import pytest

from scripts.llm_tag_recipes import tag_with_checkpoint


class Client:
    def __init__(self, fail_at=None):
        self.calls = 0
        self.fail_at = fail_at

    def generate(self, *args, **kwargs):
        self.calls += 1
        if self.calls == self.fail_at:
            raise RuntimeError("offline")
        return '{"spicy_level": 1, "meal_types": ["dinner"], "diet_type": "vegetarian", "dish_role": ["side"]}'


def test_resume_reuses_success_and_retries_failed_record(tmp_path):
    recipes = [{"name": f"菜{i}", "ingredients": {"白菜": "100g"}, "steps": ["煮熟"]} for i in range(3)]
    checkpoint = tmp_path / "checkpoint.json"
    first = Client(fail_at=2)
    partial, attempted, completed = tag_with_checkpoint(recipes, first, checkpoint)
    assert (attempted, completed, first.calls) == (2, 1, 2)
    assert [r["quality_tag_status"] for r in partial] == ["model", "pending", "pending"]
    second = Client()
    result, attempted, completed = tag_with_checkpoint(recipes, second, checkpoint, resume=True)
    assert (attempted, completed, second.calls) == (2, 3, 2)
    assert all(r["quality_tag_status"] == "model" for r in result)
    with pytest.raises(ValueError, match="不匹配"):
        tag_with_checkpoint(recipes[:-1], second, checkpoint, resume=True)
    with pytest.raises(FileExistsError):
        tag_with_checkpoint(recipes, second, checkpoint)


def test_resume_rejects_changed_model_or_endpoint(tmp_path):
    recipes = [{"name": "蒸蛋", "ingredients": {}, "steps": []}]
    checkpoint = tmp_path / "checkpoint.json"
    first = Client()
    first.model, first.base_url = "model-a", "https://example.test/v1"
    tag_with_checkpoint(recipes, first, checkpoint)
    second = Client()
    second.model, second.base_url = "model-b", first.base_url
    with pytest.raises(ValueError, match="模型"):
        tag_with_checkpoint(recipes, second, checkpoint, resume=True)
    second.model, second.base_url = first.model, "https://other.test/v1"
    with pytest.raises(ValueError, match="模型"):
        tag_with_checkpoint(recipes, second, checkpoint, resume=True)
    assert second.calls == 0
