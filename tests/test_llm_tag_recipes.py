import json

from llm_qwen import QwenAPIError
from scripts.llm_tag_recipes import _validate_tags, tag_recipes
from skills.recipe_quality import label_input_digest


class FakeClient:
    def __init__(self, response):
        self.response = response

    def generate(self, *_args, **_kwargs):
        if isinstance(self.response, Exception):
            raise self.response
        return json.dumps(self.response)


def test_model_tags_are_added_without_replacing_legacy_tags():
    original = {"name": "清蒸鱼", "ingredients": {"鱼": "300g"}, "steps": ["蒸熟"], "tags": {"spicy": "none"}}
    tagged = tag_recipes([original], FakeClient({
        "spicy_level": 0, "meal_types": ["lunch"], "diet_type": "meat", "dish_role": ["main"],
    }))[0]
    assert tagged["tags"] == original["tags"]
    assert tagged["quality_tags"]["dish_role"] == ["main"]
    assert tagged["quality_tag_status"] == "model"
    assert tagged["quality_input_sha256"] == label_input_digest(original)


def test_invalid_model_tags_fall_back_and_keep_error_type_only():
    tagged = tag_recipes([{"name": "水煮肉片", "ingredients": {}, "steps": []}], FakeClient(ValueError("secret")))[0]
    assert tagged["quality_tag_status"] == "rule_fallback"
    assert tagged["quality_tag_error"] == "ValueError"
    assert "secret" not in str(tagged)
    assert tagged["quality_tags"]["spicy_level"] == 2


def test_unknown_spice_is_not_invented_as_non_spicy():
    tagged = tag_recipes([{"name": "家常菜", "ingredients": {}, "steps": []}], FakeClient(ValueError()))[0]
    assert tagged["quality_tags"]["spicy_level"] is None
    assert _validate_tags({"spicy_level": None, "meal_types": [], "diet_type": "unknown", "dish_role": ["unknown"]})["spicy_level"] is None


def test_quality_tag_schema_rejects_out_of_range_spice():
    try:
        _validate_tags({"spicy_level": 4, "meal_types": [], "diet_type": "unknown", "dish_role": []})
    except ValueError:
        pass
    else:
        raise AssertionError("expected invalid spicy level to be rejected")


def test_batch_tagging_stops_model_calls_after_budget_is_exhausted():
    class BudgetClient:
        calls = 0

        def generate(self, *_args, **_kwargs):
            self.calls += 1
            raise QwenAPIError("本次请求已达到模型 token 预算")

    client = BudgetClient()
    tagged = tag_recipes([{"name": f"菜{i}", "ingredients": {}, "steps": []} for i in range(4)], client)
    assert client.calls == 1
    assert len(tagged) == 4
    assert all(item["quality_tag_status"] == "rule_fallback" for item in tagged)
