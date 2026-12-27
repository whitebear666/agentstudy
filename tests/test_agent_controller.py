from __future__ import annotations

import json
import logging
from types import SimpleNamespace

from agent_controller import AgentController
from conversation import ConversationState


def test_pantry_update_failure_logs_safe_json_and_hides_exception(caplog):
    controller = object.__new__(AgentController)

    class BrokenPantry:
        def parse_user_input(self, _text):
            raise RuntimeError("provider secret and request payload")

    controller.pantry = BrokenPantry()

    with caplog.at_level(logging.ERROR, logger="agent_controller"):
        response = controller.update_pantry("家里有鸡蛋")

    assert response == "冰箱库存更新失败，请稍后重试。"
    assert "provider secret" not in response
    record = next(record for record in caplog.records if record.levelno == logging.ERROR)
    event = json.loads(record.message)
    assert event == {"event": "pantry_update_failed", "error_type": "RuntimeError"}
    assert record.exc_info is None
    assert "provider secret" not in caplog.text


def test_controller_keeps_bounded_user_and_assistant_history_in_memory():
    controller = object.__new__(AgentController)
    controller.state = ConversationState()
    controller.agent = SimpleNamespace(last_model_usage=None)
    controller._handle_user_message = lambda text: f"答复：{text}"

    for index in range(8):
        controller.handle_user_message(f"问题{index}")

    assert len(controller.state.history) == 12
    assert controller.state.history[:2] == [
        {"role": "user", "content": "问题2"},
        {"role": "assistant", "content": "答复：问题2"},
    ]
    assert controller.state.history[-2:] == [
        {"role": "user", "content": "问题7"},
        {"role": "assistant", "content": "答复：问题7"},
    ]


def test_reset_does_not_repopulate_cleared_conversation_history():
    controller = object.__new__(AgentController)
    controller.state = ConversationState()
    controller.state.history = [{"role": "user", "content": "之前的内容"}]
    controller.agent = SimpleNamespace(last_model_usage=None)

    def reset_state(_text):
        controller.state = ConversationState()
        return "已重置本次会话。你可以重新描述需求。"

    controller._handle_user_message = reset_state

    controller.handle_user_message("重置")

    assert controller.state.history == []


def test_controller_passes_prior_turns_to_command_parser(monkeypatch):
    controller = object.__new__(AgentController)
    controller.state = ConversationState()
    controller.state.history = [
        {"role": "user", "content": "两个人做晚饭"},
        {"role": "assistant", "content": "已记住两个人。"},
    ]
    controller.agent = SimpleNamespace(last_model_usage=None, last_tool_usage=None, last_tool_trace=[])
    captured = {}

    def parse(text, retries, history):
        captured["input"] = text
        captured["history"] = list(history)
        from command_schema import Command
        return Command.from_dict({"intent": "help"})

    monkeypatch.setattr("agent_controller.parse_command_with_qwen", parse)

    controller.handle_user_message("那预算呢？")

    assert captured == {
        "input": "那预算呢？",
        "history": [
            {"role": "user", "content": "两个人做晚饭"},
            {"role": "assistant", "content": "已记住两个人。"},
        ],
    }
