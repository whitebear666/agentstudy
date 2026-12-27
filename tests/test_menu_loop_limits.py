import pytest

from app.agents.menu_proposal import menu_loop_limits
from llm_qwen import constrain_model_usage, track_model_usage


def test_menu_limits_defaults_and_overrides(monkeypatch):
    monkeypatch.setattr("llm_qwen.get_config_value", lambda name, default: default)
    assert menu_loop_limits() == {"max_total_tokens": 8000, "timeout_seconds": 35, "max_steps": 4}
    values = {"MEAL_AGENT_MENU_MAX_TOKENS": "2000", "MEAL_AGENT_MENU_TIMEOUT_SECONDS": "2.5",
              "MEAL_AGENT_MENU_MAX_TOOL_STEPS": "2"}
    monkeypatch.setattr("llm_qwen.get_config_value", lambda name, default: values.get(name, default))
    assert menu_loop_limits() == {"max_total_tokens": 2000, "timeout_seconds": 2.5, "max_steps": 2}


@pytest.mark.parametrize("name,value", [
    ("MEAL_AGENT_MENU_MAX_TOKENS", "0"), ("MEAL_AGENT_MENU_MAX_TOKENS", "bad"),
    ("MEAL_AGENT_MENU_TIMEOUT_SECONDS", "nan"), ("MEAL_AGENT_MENU_TIMEOUT_SECONDS", "601"),
    ("MEAL_AGENT_MENU_MAX_TOOL_STEPS", "11"),
])
def test_invalid_menu_limits_rejected(monkeypatch, name, value):
    monkeypatch.setattr("llm_qwen.get_config_value", lambda key, default: value if key == name else default)
    with pytest.raises(ValueError, match="配置"):
        menu_loop_limits()


def test_menu_limits_cannot_expand_outer_budget():
    with track_model_usage(1000, 3) as outer:
        with constrain_model_usage(**{"budget_tokens": 8000, "budget_seconds": 35}) as inner:
            assert inner is outer
            assert inner.budget_tokens == 1000
            assert inner.remaining_seconds() <= 3
