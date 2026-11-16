"""Qwen key 可见性检查脚本。

作用：
    安全检查项目能否找到 Qwen API key，只输出来源和长度，不输出真实
    key。适合排查 .env 或环境变量配置问题。

关联模块：
    llm_qwen.py 提供 qwen_key_diagnostics()。
    qwen_smoke_test.py 用于进一步验证真实 API 调用。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from llm_qwen import get_qwen_client, qwen_key_diagnostics


def main() -> None:
    print("Qwen key lookup:")
    found_any = False
    for item in qwen_key_diagnostics():
        status = "FOUND" if item["found"] else "missing"
        if item["found"]:
            found_any = True
        print(f"- {item['source']}: {status}, length={item['length']}")

    if not found_any:
        print("\nNo Qwen key found. Recommended local setup:")
        print("1. Copy .env.example to .env")
        print("2. Put QWEN_API_KEY=your_real_key in .env")
        return

    try:
        get_qwen_client()
    except Exception as exc:
        print(f"\nKey was found, but client init failed: {exc}")
    else:
        print("\nKey was found and Qwen client can initialize.")


if __name__ == "__main__":
    main()
