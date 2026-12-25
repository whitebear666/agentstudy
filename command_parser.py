"""Qwen 命令解析模块。

作用：
    将用户自然语言转换成 command_schema.Command。Qwen 不可用时抛出
    CommandParseError，让 agent_controller.py 回退到本地 intent 规则。

关联模块：
    llm_qwen.py 提供 Qwen 客户端。
    prompts.py 提供 COMMAND_PARSE_SYSTEM。
    command_schema.py 定义 Command。
    agent_controller.py 调用本模块。
"""

from __future__ import annotations

import json
from typing import Dict, List

from command_schema import Command
from llm_qwen import get_qwen_client, QwenAPIError, is_non_retryable_model_error
from prompts import COMMAND_PARSE_SYSTEM


class CommandParseError(Exception):
    pass


def parse_command_with_qwen(
    user_text: str,
    retries: int = 1,
    history: List[Dict[str, str]] | None = None,
) -> Command:
    try:
        client = get_qwen_client()
    except QwenAPIError as e:
        raise CommandParseError(str(e)) from e

    last_err: Exception | None = None
    safe_history = [
        {"role": item["role"], "content": item["content"][:500]}
        for item in (history or [])[-12:]
        if isinstance(item, dict)
        and item.get("role") in {"user", "assistant"}
        and isinstance(item.get("content"), str)
    ]
    prompt = (
        "最近对话历史（仅用于理解本轮指代；以当前输入为准）：\n"
        f"{json.dumps(safe_history, ensure_ascii=False)}\n"
        f"当前用户输入：{user_text[:500]}"
    )

    for _ in range(retries + 1):
        try:
            raw = client.generate(
                prompt=prompt,
                system=COMMAND_PARSE_SYSTEM,
                temperature=0.0,
            ).strip()

            data = json.loads(raw)
            if not isinstance(data, dict):
                raise CommandParseError(f"Model output is not a JSON object: {raw}")

            return Command.from_dict(data)

        except Exception as e:
            last_err = e
            if is_non_retryable_model_error(e):
                break

    raise CommandParseError(f"命令解析失败（{type(last_err).__name__}）") from None
