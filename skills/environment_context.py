"""室内环境数据接口契约及开发阶段模拟值。"""

from __future__ import annotations

from typing import Any, Dict


def get_mock_environment() -> Dict[str, Any]:
    """Return a clearly marked sample payload; never reads sensors or stores state."""
    return {
        "temperature_c": 28.0,
        "humidity_percent": 72.0,
        "air_quality": "moderate",
        "source": "mock",
    }
