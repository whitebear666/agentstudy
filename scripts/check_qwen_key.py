"""模型接口配置诊断脚本。

作用：
    检查项目能否发现并初始化当前默认模型接口。Qwen 密钥诊断只输出来源
    和长度，不输出真实密钥；本脚本不发起网络请求。

关联模块：
    llm_qwen.py 提供密钥诊断、可用模型枚举和客户端初始化。
    qwen_smoke_test.py 用于进一步验证真实 API 调用。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from llm_qwen import available_providers, get_default_provider, get_qwen_client, qwen_key_diagnostics


def main() -> int:
    print("模型接口配置检查：")
    for item in qwen_key_diagnostics():
        status = "已找到" if item["found"] else "未找到"
        source = item["source"].replace("process env:", "进程环境变量：").replace("windows env:", "Windows 环境变量：")
        print(f"- {source}：{status}，长度={item['length']}")

    providers = available_providers()
    if not providers:
        print("\n未发现可用的模型接口配置；项目仍可启动并使用本地规则功能。")
        return 1

    print("可用模型：")
    for provider in providers:
        print(f"- {provider['name']}（{provider['id']}），模型：{provider['model']}")

    try:
        get_qwen_client()
    except Exception as exc:  # noqa: BLE001 - diagnostic must never reveal provider secrets
        print(f"\n默认模型 {get_default_provider()} 初始化失败（{type(exc).__name__}）；仍可使用本地规则功能。")
        return 1

    print(f"\n默认模型 {get_default_provider()} 配置可用；真实 API 连通性需另行执行模型调用测试。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
