"""Qwen API 连通性测试脚本。

作用：
    手动验证项目是否能读取 key，并真正请求到 Qwen API。

关联模块：
    llm_qwen.py 提供 get_qwen_client()。
    scripts/check_qwen_key.py 用于只检查 key 可见性、不发起 API 请求。
"""

from __future__ import annotations

from llm_qwen import QwenAPIError, get_qwen_client


def main() -> int:
    try:
        client = get_qwen_client()
        answer = client.generate(
            prompt="用一句话解释什么是智能体（AI Agent）。",
            system="你是一个简洁的中文助手，只输出一句话，不要换行。",
            temperature=0.2,
        )
    except QwenAPIError as exc:
        print(f"模型 API 测试失败：{exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - keep unexpected provider details out of console output
        print(f"模型 API 测试失败（{type(exc).__name__}）；请检查模型配置和网络连接。")
        return 1

    print(f"模型 API 连通，回答：{answer}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
