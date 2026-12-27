import hashlib
import json

import pytest

from scripts.migrate_verified_labels import migrate_labels
from scripts.llm_tag_recipes import SYSTEM
from skills.recipe_quality import label_input_digest


def sample():
    historical = [{"name": "蒸蛋", "ingredients": {"鸡蛋": "2个"}, "steps": ["蒸熟"]}]
    tags = {"spicy_level": 0, "meal_types": ["breakfast"], "diet_type": "vegetarian",
            "dish_role": ["side"]}
    encoded = json.dumps(historical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    checkpoint = {"input_sha256": hashlib.sha256(encoded.encode()).hexdigest(),
                  "label_identity": {"schema_version": 1, "model": {"model": "test"},
                                     "contract_sha256": hashlib.sha256(SYSTEM.encode()).hexdigest()},
                  "completed": {"0": {**historical[0], "quality_tag_status": "model",
                                      "quality_tags": tags}}}
    return historical, checkpoint


def test_migrate_only_unchanged_inputs():
    historical, checkpoint = sample()
    result = migrate_labels(historical, historical, checkpoint)
    assert result[0]["quality_input_sha256"] == label_input_digest(historical[0])
    changed = [{**historical[0], "steps": ["煮熟"]}]
    assert migrate_labels(historical, changed, checkpoint) == []


def test_reject_mismatched_history_and_records():
    historical, checkpoint = sample()
    with pytest.raises(ValueError):
        migrate_labels([], historical, checkpoint)
    checkpoint["completed"]["0"]["steps"] = ["煮熟"]
    with pytest.raises(ValueError):
        migrate_labels(historical, historical, checkpoint)


def test_reject_duplicate_current_names_and_invalid_indices():
    historical, checkpoint = sample()
    with pytest.raises(ValueError):
        migrate_labels(historical, historical * 2, checkpoint)
    checkpoint["completed"]["00"] = checkpoint["completed"]["0"]
    with pytest.raises(ValueError):
        migrate_labels(historical, historical, checkpoint)
