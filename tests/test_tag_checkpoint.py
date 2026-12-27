import pytest
import io
from urllib.error import HTTPError

from llm_qwen import QwenAPIError

from scripts.llm_tag_recipes import tag_with_checkpoint
from skills.recipe_quality import clean_recipe_object


class Client:
    def __init__(self, fail_at=None):
        self.calls = 0
        self.fail_at = fail_at

    def generate(self, *args, **kwargs):
        self.calls += 1
        if self.calls == self.fail_at:
            raise RuntimeError("offline")
        return '{"spicy_level": 1, "meal_types": ["dinner"], "diet_type": "vegetarian", "dish_role": ["side"]}'


def test_audit_priority_preserves_checkpoint_indices_and_output_order(tmp_path):
    recipes = [{"name": f"菜{i}", "ingredients": {}, "steps": []} for i in range(4)]
    seen = []

    class RecordingClient(Client):
        def generate(self, prompt, **kwargs):
            import json
            seen.append(json.loads(prompt)["name"])
            return super().generate(prompt, **kwargs)

    checkpoint = tmp_path / "checkpoint.json"
    result, attempted, completed = tag_with_checkpoint(
        recipes, RecordingClient(), checkpoint, limit=2, priority_names=["菜3", "菜1"])
    assert seen == ["菜1", "菜3"]
    assert (attempted, completed) == (2, 2)
    assert [item["name"] for item in result] == [item["name"] for item in recipes]
    assert [item["quality_tag_status"] for item in result] == ["pending", "model", "pending", "model"]
    result, attempted, completed = tag_with_checkpoint(recipes, Client(), checkpoint, resume=True)
    assert (attempted, completed) == (2, 4)


def test_audit_priority_rejects_missing_or_ambiguous_names(tmp_path):
    recipes = [{"name": "重复"}, {"name": "重复"}]
    for names in (["不存在"], ["重复"]):
        client = Client()
        with pytest.raises(ValueError, match="优先菜名"):
            tag_with_checkpoint(recipes, client, tmp_path / "checkpoint.json", priority_names=names)
        assert client.calls == 0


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
    assert clean_recipe_object(result[0])["tags"]["quality_source"] == "model"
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


def test_resume_rejects_unverified_legacy_checkpoint(tmp_path):
    import json

    recipes = [{"name": "蒸蛋", "ingredients": {"鸡蛋": "2个"}, "steps": ["蒸熟"]}]
    checkpoint = tmp_path / "checkpoint.json"
    client = Client()
    tag_with_checkpoint(recipes, client, checkpoint)
    saved = json.loads(checkpoint.read_text(encoding="utf-8"))
    del saved["completed"]["0"]["quality_input_sha256"]
    checkpoint.write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="记录无效"):
        tag_with_checkpoint(recipes, client, checkpoint, resume=True)


def test_failed_attempt_reports_only_error_type(tmp_path):
    diagnostics = {}
    result, attempted, completed = tag_with_checkpoint(
        [{"name": "蒸蛋", "ingredients": {}, "steps": []}],
        Client(fail_at=1), tmp_path / "checkpoint.json", diagnostics=diagnostics,
    )
    assert (attempted, completed) == (1, 0)
    assert result[0]["quality_tag_status"] == "pending"
    assert diagnostics == {"error_type": "RuntimeError"}


def test_first_failure_leaves_resumable_identity(tmp_path):
    recipes = [{"name": "蒸蛋", "ingredients": {"鸡蛋": "2个"}, "steps": ["蒸熟"]}]
    checkpoint = tmp_path / "checkpoint.json"
    tag_with_checkpoint(recipes, Client(fail_at=1), checkpoint)
    assert checkpoint.exists()
    with pytest.raises(ValueError, match="不匹配"):
        tag_with_checkpoint([{"name": "其他菜"}], Client(), checkpoint, resume=True)
    result, attempted, completed = tag_with_checkpoint(recipes, Client(), checkpoint, resume=True)
    assert (attempted, completed) == (1, 1)
    assert result[0]["quality_tag_status"] == "model"


def test_diagnostics_expose_status_without_sensitive_error_text(tmp_path):
    class FailingClient:
        def generate(self, *args, **kwargs):
            raise QwenAPIError("secret response") from HTTPError("https://example.test", 401, "secret", {}, None)

    diagnostics = {}
    tag_with_checkpoint([{"name": "蒸蛋", "ingredients": {}, "steps": []}], FailingClient(),
                        tmp_path / "checkpoint.json", diagnostics=diagnostics)
    assert diagnostics == {"error_type": "QwenAPIError", "http_status": 401}


def test_diagnostics_allowlist_provider_codes(tmp_path):
    class FailingClient:
        def generate(self, *args, **kwargs):
            error = HTTPError("https://example.test", 400, "secret", {}, io.BytesIO(
                b'{"code":"Arrearage","message":"secret"}'))
            raise QwenAPIError("secret") from error

    diagnostics = {}
    tag_with_checkpoint([{"name": "蒸蛋", "ingredients": {}, "steps": []}], FailingClient(),
                        tmp_path / "checkpoint.json", diagnostics=diagnostics)
    assert diagnostics == {"error_type": "QwenAPIError", "http_status": 400, "provider_code": "Arrearage"}
