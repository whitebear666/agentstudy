"""Qwen API 连通性测试脚本。

作用：
    手动验证项目是否能读取 key，并真正请求到 Qwen API。

关联模块：
    llm_qwen.py 提供 get_qwen_client()。
    scripts/check_qwen_key.py 用于只检查 key 可见性、不发起 API 请求。
"""

from __future__ import annotations

import argparse
import os
import sys

from llm_qwen import QwenAPIError, get_qwen_client, safe_model_error_details


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="验证模型 API 配置和真实连通性")
    parser.add_argument("--direct", action="store_true", help="仅本次测试绕过 HTTP(S) 代理")
    args = parser.parse_args(argv if argv is not None else [])

    try:
        client = get_qwen_client()
        proxy_names = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
        saved_proxies = {name: os.environ.pop(name) for name in proxy_names if args.direct and name in os.environ}
        try:
            answer = client.generate(
                prompt="用一句话解释什么是智能体（AI Agent）。",
                system="你是一个简洁的中文助手，只输出一句话，不要换行。",
                temperature=0.2,
            )
        finally:
            os.environ.update(saved_proxies)
    except QwenAPIError as exc:
        details = safe_model_error_details(exc)
        if details.get("provider_code") == "Arrearage":
            print("模型 API 测试失败：账户欠费，请在供应商控制台核对账单。")
        else:
            status = details.get("http_status", "未知")
            print(f"模型 API 测试失败（HTTP {status}）；请检查接口配置和网络。")
        return 1
    except Exception as exc:  # noqa: BLE001 - keep unexpected provider details out of console output
        print(f"模型 API 测试失败（{type(exc).__name__}）；请检查模型配置和网络连接。")
        return 1

    print(f"模型 API 连通，回答：{answer}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
