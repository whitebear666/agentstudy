from __future__ import annotations

import json

import command_parser


def test_command_parser_sends_only_bounded_user_assistant_history(monkeypatch):
    captured = {}

    class FakeClient:
        def generate(self, prompt, system, temperature):
            captured["prompt"] = prompt
            return '{"intent":"update_prefs","updates":{}}'

    monkeypatch.setattr(command_parser, "get_qwen_client", lambda: FakeClient())
    history = [
        {"role": "system", "content": "do not forward"},
        *[
            {"role": "user" if index % 2 == 0 else "assistant", "content": str(index) * 600}
            for index in range(14)
        ],
    ]

    command_parser.parse_command_with_qwen("按刚才的要求", history=history)

    prompt_history = json.loads(captured["prompt"].split("最近对话历史（仅用于理解本轮指代；以当前输入为准）：\n", 1)[1].split("\n当前用户输入：", 1)[0])
    assert len(prompt_history) == 12
    assert all(item["role"] in {"user", "assistant"} for item in prompt_history)
    assert all(len(item["content"]) <= 500 for item in prompt_history)
    assert "do not forward" not in captured["prompt"]
