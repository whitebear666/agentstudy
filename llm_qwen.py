"""Qwen API 客户端和 key 读取模块。

作用：
    封装 DashScope/Qwen HTTP 请求，并按顺序从环境变量、Windows 用户/
    系统环境变量、项目 .env、当前目录 .env、用户目录 .qwen.env 中读取
    API key。

关联模块：
    command_parser.py 和 prefs_extractor.py 调用 get_qwen_client()。
    scripts/check_qwen_key.py 使用诊断函数检查 key 是否可见。
    qwen_smoke_test.py 使用本模块验证真实 API 调用。
"""

# llm_qwen.py
from __future__ import annotations

import json
import os
import urllib.request
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


class QwenAPIError(Exception):
    pass


KEY_NAMES = ["QWEN_API_KEY", "DASHSCOPE_API_KEY", "ALIYUN_API_KEY"]
COMPATIBLE_PROVIDERS = {
    "deepseek": ("DeepSeek", "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL"),
    "siliconflow": ("硅基流动", "SILICONFLOW_API_KEY", "SILICONFLOW_BASE_URL", "SILICONFLOW_MODEL"),
    "openai": ("OpenAI", "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL"),
}
COMPATIBLE_ALIASES = {"openai_compatible", "openai", "deepseek", "siliconflow"}
PROJECT_ROOT = Path(__file__).resolve().parent
_provider_override: ContextVar[Optional[str]] = ContextVar("ai_provider_override", default=None)


def set_provider_override(provider: Optional[str]):
    return _provider_override.set(provider)


def reset_provider_override(token) -> None:
    _provider_override.reset(token)


def available_providers() -> List[Dict[str, str]]:
    providers = []
    if _get_env_key(KEY_NAMES):
        providers.append({"id": "qwen", "name": "通义千问", "model": _get_config_value("QWEN_MODEL", "qwen-turbo")})
    generic = _generic_compatible_config()
    if generic:
        providers.append({
            "id": "openai-compatible",
            "name": _get_config_value("AI_PROVIDER_NAME", "兼容接口模型"),
            "model": generic[1],
        })
    for provider_id, (name, key_name, base_name, model_name) in COMPATIBLE_PROVIDERS.items():
        config = _named_compatible_config(key_name, base_name, model_name)
        if config:
            providers.append({"id": provider_id, "name": name, "model": config[1]})
    return providers


def get_default_provider() -> str:
    """Resolve the configured default, falling back to the first usable model."""
    configured = _get_config_value("AI_PROVIDER", "qwen").strip().lower()
    providers = available_providers()
    available = {item["id"] for item in providers}
    if configured in available:
        return configured
    if configured in COMPATIBLE_ALIASES:
        named_provider = "openai-compatible" if configured == "openai_compatible" else configured
        if named_provider in available:
            return named_provider
        if "openai-compatible" in available:
            return "openai-compatible"
    if configured in {"qwen", "dashscope"} and "qwen" in available:
        return "qwen"
    return providers[0]["id"] if providers else configured


def _normalize_chat_completions_url(base_url: str) -> str:
    if not base_url.endswith("/chat/completions"):
        return base_url.rstrip("/") + "/chat/completions"
    return base_url


def _named_compatible_config(key_name: str, base_name: str, model_name: str):
    key = _get_env_key([key_name])
    base_url = _get_config_value(base_name)
    model = _get_config_value(model_name)
    if not key or not base_url or not model:
        return None
    return key, model, _normalize_chat_completions_url(base_url)


def _generic_compatible_config():
    key = _get_env_key(["AI_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "SILICONFLOW_API_KEY"])
    base_url = _get_config_value("AI_BASE_URL")
    model = _get_config_value("AI_MODEL")
    if not key or not base_url or not model:
        return None
    return key, model, _normalize_chat_completions_url(base_url)


@dataclass
class QwenClient:
    api_key: str
    model: str = "qwen-turbo"
    base_url: str = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"

    def generate(self, prompt: str, system: Optional[str] = None, temperature: float = 0.2,
                 response_format: Optional[dict] = None) -> str:
        """
        Minimal text generation call.
        Returns the generated text (best-effort).
        """
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        # DashScope 通常使用 prompt / messages 之一。这里用 messages 形式更接近 chat。
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "input": {"messages": messages},
            "parameters": {"temperature": temperature},
        }
        if response_format is not None:
            payload.setdefault("parameters", {})
            payload["parameters"]["response_format"] = response_format

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.base_url, data=data, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8")
        except Exception as e:
            raise QwenAPIError(f"HTTP request failed: {e}")

        try:
            obj = json.loads(raw)
        except Exception:
            raise QwenAPIError(f"Non-JSON response: {raw[:2000]}")

        # best-effort parse
        if "output" not in obj:
            raise QwenAPIError(f"Unexpected response: {obj}")

        output = obj["output"]
        # 常见字段：output.text 或 output.choices[0].message.content
        if isinstance(output, dict) and "text" in output and isinstance(output["text"], str):
            return output["text"].strip()

        if isinstance(output, dict) and "choices" in output and output["choices"]:
            msg = output["choices"][0].get("message", {})
            content = msg.get("content")
            if isinstance(content, str):
                return content.strip()

        raise QwenAPIError(f"Cannot extract text from response: {obj}")


@dataclass
class OpenAICompatibleClient:
    """Client for providers exposing the OpenAI Chat Completions protocol."""

    api_key: str
    model: str
    base_url: str

    def generate(self, prompt: str, system: Optional[str] = None, temperature: float = 0.2,
                 response_format: Optional[dict] = None) -> str:
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if response_format:
            payload["response_format"] = response_format
        request = urllib.request.Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise QwenAPIError(f"兼容模型接口请求失败: {exc}") from exc
        try:
            content = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise QwenAPIError(f"兼容模型接口响应格式异常: {result}") from exc
        if not isinstance(content, str):
            raise QwenAPIError("兼容模型接口未返回文本内容")
        return content.strip()


def _candidate_dotenv_paths() -> List[Path]:
    paths = [
        PROJECT_ROOT / ".env",
        Path.cwd() / ".env",
        Path.home() / ".qwen.env",
    ]
    unique: List[Path] = []
    for path in paths:
        if path not in unique:
            unique.append(path)
    return unique


def _read_dotenv_key(names: List[str]) -> Optional[str]:
    for env_path in _candidate_dotenv_paths():
        key = _read_key_from_file(env_path, names)
        if key:
            return key
    return None


def _read_key_from_file(env_path: Path, names: List[str]) -> Optional[str]:
    if not env_path.exists():
        return None

    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() in names:
            value = value.strip().strip('"').strip("'")
            if value:
                return value
    return None


def _read_windows_env_key(names: List[str]) -> Optional[str]:
    if os.name != "nt":
        return None

    try:
        import winreg
    except Exception:
        return None

    locations = [
        (winreg.HKEY_CURRENT_USER, r"Environment"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    ]
    for hive, subkey in locations:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                for name in names:
                    try:
                        value, _ = winreg.QueryValueEx(key, name)
                    except FileNotFoundError:
                        continue
                    if isinstance(value, str) and value.strip():
                        return value.strip()
        except OSError:
            continue
    return None


def _get_env_key(names: List[str]) -> Optional[str]:
    for name in names:
        candidates = [os.getenv(name), _read_windows_env_key([name]), _read_dotenv_key([name])]
        for value in candidates:
            if value and value.strip() and value.strip().upper() not in {
                "YOUR_API_KEY_HERE", "YOUR_PROVIDER_API_KEY", "CHANGEME", "CHANGE_ME", "REPLACE_ME"
            }:
                return value.strip()
    return None


def _get_config_value(name: str, default: str = "") -> str:
    """Read non-secret provider settings from process env or the same local env files."""
    value = os.getenv(name)
    if value and value.strip():
        return value.strip()
    value = _read_windows_env_key([name])
    if value and value.strip():
        return value.strip()
    value = _read_dotenv_key([name])
    return value.strip() if value and value.strip() else default


def get_qwen_client():
    provider = (_provider_override.get() or get_default_provider()).strip().lower()
    if provider in {"qwen", "dashscope"}:
        key = _get_env_key(KEY_NAMES)
        if not key:
            raise QwenAPIError("缺少 QWEN_API_KEY（也支持 DASHSCOPE_API_KEY 和 .env）")
        return QwenClient(api_key=key, model=_get_config_value("QWEN_MODEL", "qwen-turbo"))
    if provider in COMPATIBLE_PROVIDERS:
        _, key_name, base_name, model_name = COMPATIBLE_PROVIDERS[provider]
        config = _named_compatible_config(key_name, base_name, model_name)
        if config:
            key, model, base_url = config
            return OpenAICompatibleClient(api_key=key, model=model, base_url=base_url)
    if provider in {"openai-compatible", *COMPATIBLE_ALIASES}:
        config = _generic_compatible_config()
        if config:
            key, model, base_url = config
            return OpenAICompatibleClient(api_key=key, model=model, base_url=base_url)
        raise QwenAPIError("兼容模型需配置密钥、接口地址和模型名称")
    raise QwenAPIError(f"不支持的 AI_PROVIDER: {provider}")


def qwen_key_diagnostics() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []

    for name in KEY_NAMES:
        value = os.getenv(name)
        results.append(
            {
                "source": f"process env:{name}",
                "found": bool(value),
                "length": len(value) if value else 0,
            }
        )

    if os.name == "nt":
        for name in KEY_NAMES:
            value = _read_windows_env_key([name])
            results.append(
                {
                    "source": f"windows env:{name}",
                    "found": bool(value),
                    "length": len(value) if value else 0,
                }
            )

    for env_path in _candidate_dotenv_paths():
        for name in KEY_NAMES:
            value = _read_key_from_file(env_path, [name])
            results.append(
                {
                    "source": f"{env_path}:{name}",
                    "found": bool(value),
                    "length": len(value) if value else 0,
                }
            )

    return results
