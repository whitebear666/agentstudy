"""Qwen API 客户端和 key 读取模块。

作用：
    封装 DashScope/Qwen HTTP 请求，并按顺序从环境变量、Windows 用户/
    系统环境变量、项目根目录 .env、用户目录 .qwen.env 中读取
    API key。

关联模块：
    command_parser.py 和 prefs_extractor.py 调用 get_qwen_client()。
    scripts/check_qwen_key.py 使用诊断函数检查 key 是否可见。
    qwen_smoke_test.py 使用本模块验证真实 API 调用。
"""

# llm_qwen.py
from __future__ import annotations

import json
import math
import os
import time
import urllib.request
from urllib.error import HTTPError
from urllib.parse import urlsplit
from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


class QwenAPIError(Exception):
    pass


def safe_model_error_details(error: Exception) -> Dict[str, Any]:
    """仅提取 HTTP 状态与已知服务端错误码，不返回响应正文。"""
    seen = set()
    current = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, HTTPError):
            details = {"http_status": current.code}
            try:
                code = json.loads(current.read(8192)).get("code")
                if code in ("InvalidParameter", "InvalidApiKey", "InvalidInput", "AccessDenied",
                            "Arrearage", "ModelNotFound", "DataInspectionFailed", "Throttling"):
                    details["provider_code"] = code
            except (ValueError, AttributeError, OSError):
                pass
            return details
        current = current.__cause__ or current.__context__
    return {}


def is_non_retryable_model_error(error: Exception) -> bool:
    """请求或账户配置错误不会因立即重试而恢复。"""
    seen = set()
    current = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, HTTPError):
            return current.code in {400, 401, 402, 403, 404, 422}
        current = current.__cause__ or current.__context__
    return False


def _usage_summary(usage: Any, prompt: str, system: Optional[str], answer: str) -> Dict[str, Any]:
    if isinstance(usage, dict):
        input_tokens = usage.get("input_tokens", usage.get("prompt_tokens"))
        output_tokens = usage.get("output_tokens", usage.get("completion_tokens"))
        if isinstance(input_tokens, (int, float)) and isinstance(output_tokens, (int, float)):
            return {
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "total_tokens": int(usage.get("total_tokens", input_tokens + output_tokens)),
                "source": "provider",
            }
    text = (system or "") + prompt + answer
    estimated = _estimate_tokens(text)
    return {"input_tokens": None, "output_tokens": None, "total_tokens": estimated, "source": "estimated_utf8"}


def _estimate_tokens(text: str) -> int:
    # UTF-8 byte count is only a rough proxy; bias upward to avoid undercounting ASCII prompts.
    return max(1, math.ceil(len(text.encode("utf-8")) * 0.75))


KEY_NAMES = ["QWEN_API_KEY", "DASHSCOPE_API_KEY", "ALIYUN_API_KEY"]
QWEN_TEXT_ENDPOINT = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
QWEN_MULTIMODAL_ENDPOINT = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
COMPATIBLE_PROVIDERS = {
    "deepseek": ("DeepSeek", "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL"),
    "siliconflow": ("硅基流动", "SILICONFLOW_API_KEY", "SILICONFLOW_BASE_URL", "SILICONFLOW_MODEL"),
    "openai": ("OpenAI", "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL"),
}
COMPATIBLE_ALIASES = {"openai_compatible", "openai", "deepseek", "siliconflow"}
PROJECT_ROOT = Path(__file__).resolve().parent
_provider_override: ContextVar[Optional[str]] = ContextVar("ai_provider_override", default=None)
_usage_tracker: ContextVar[Optional["ModelUsageTracker"]] = ContextVar("model_usage_tracker", default=None)


class ModelUsageTracker:
    """Per-request budget and usage aggregation; never stores prompts or completions."""

    def __init__(self, budget_tokens: int, budget_seconds: float = 120):
        self.budget_tokens = max(256, int(budget_tokens))
        self.budget_seconds = min(600.0, max(1.0, float(budget_seconds)))
        self.started_at = time.monotonic()
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_tokens = 0
        self.models = set()
        self.providers = set()
        self.sources = set()
        self.budget_exceeded = False
        self.time_budget_exceeded = False

    def begin(self, prompt: str, system: Optional[str]) -> int:
        if self.remaining_seconds() <= 0:
            self.time_budget_exceeded = True
            raise QwenAPIError("本次请求已达到模型时间预算")
        if self.budget_exceeded:
            raise QwenAPIError("本次请求已达到模型 token 预算")
        estimated_input = _estimate_tokens((system or "") + prompt)
        if self.total_tokens + estimated_input >= self.budget_tokens:
            self.budget_exceeded = True
            raise QwenAPIError("本次请求已达到模型 token 预算")
        self.calls += 1
        return min(4096, self.budget_tokens - self.total_tokens - estimated_input)

    def remaining_seconds(self) -> float:
        return max(0.0, self.budget_seconds - (time.monotonic() - self.started_at))

    def record(self, usage: Dict[str, Any], model: str, provider: str) -> None:
        self.input_tokens += max(0, int(usage.get("input_tokens") or 0))
        self.output_tokens += max(0, int(usage.get("output_tokens") or 0))
        self.total_tokens += max(0, int(usage.get("total_tokens", 0)))
        self.models.add(model)
        self.providers.add(provider)
        self.sources.add(usage.get("source", "estimated_utf8"))
        self.budget_exceeded = self.total_tokens > self.budget_tokens

    def summary(self) -> Dict[str, Any]:
        source = "none" if not self.sources else "provider" if self.sources == {"provider"} else "estimated_or_mixed"
        elapsed_seconds = time.monotonic() - self.started_at
        self.time_budget_exceeded = self.time_budget_exceeded or elapsed_seconds >= self.budget_seconds
        result = {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "models": sorted(self.models),
            "providers": sorted(self.providers),
            "source": source,
            "budget_tokens": self.budget_tokens,
            "budget_exceeded": self.budget_exceeded,
            "elapsed_seconds": round(elapsed_seconds, 3),
            "time_budget_seconds": self.budget_seconds,
            "time_budget_exceeded": self.time_budget_exceeded,
        }
        try:
            input_rate = float(os.getenv("MODEL_INPUT_USD_PER_MILLION_TOKENS", ""))
            output_rate = float(os.getenv("MODEL_OUTPUT_USD_PER_MILLION_TOKENS", ""))
        except ValueError:
            return result
        if source == "provider" and len(self.models) == 1 and len(self.providers) == 1 and math.isfinite(input_rate) and math.isfinite(output_rate) and input_rate >= 0 and output_rate >= 0:
            result["estimated_cost_usd"] = round(
                (self.input_tokens * input_rate + self.output_tokens * output_rate) / 1_000_000, 8
            )
        return result


@contextmanager
def track_model_usage(budget_tokens: Optional[int] = None, budget_seconds: Optional[float] = None):
    existing = _usage_tracker.get()
    if existing is not None:
        yield existing
        return
    if budget_tokens is None:
        try:
            budget_tokens = int(os.getenv("MODEL_REQUEST_TOKEN_BUDGET", "12000"))
        except ValueError:
            budget_tokens = 12000
        budget_tokens = min(100000, max(512, budget_tokens))
    if budget_seconds is None:
        try:
            budget_seconds = float(os.getenv("MODEL_REQUEST_TIME_BUDGET_SECONDS", "120"))
        except ValueError:
            budget_seconds = 120
        budget_seconds = min(600.0, max(1.0, budget_seconds))
    tracker = ModelUsageTracker(budget_tokens, budget_seconds)
    token = _usage_tracker.set(tracker)
    try:
        yield tracker
    finally:
        _usage_tracker.reset(token)


@contextmanager
def constrain_model_usage(budget_tokens: int, budget_seconds: float):
    """子循环共享调用统计，但不得放宽外层请求预算。"""
    existing = _usage_tracker.get()
    if existing is None:
        with track_model_usage(budget_tokens, budget_seconds) as tracker:
            yield tracker
        return
    old_tokens, old_seconds = existing.budget_tokens, existing.budget_seconds
    existing.budget_tokens = min(old_tokens, existing.total_tokens + max(0, budget_tokens))
    existing.budget_seconds = min(old_seconds, time.monotonic() - existing.started_at + max(0, budget_seconds))
    try:
        yield existing
    finally:
        existing.budget_tokens, existing.budget_seconds = old_tokens, old_seconds
        existing.budget_exceeded = existing.total_tokens > old_tokens


def _begin_model_call(prompt: str, system: Optional[str]) -> Optional[int]:
    tracker = _usage_tracker.get()
    if tracker is not None:
        return tracker.begin(prompt, system)
    return None


def _model_request_timeout() -> float:
    tracker = _usage_tracker.get()
    if tracker is None:
        return 60.0
    remaining = tracker.remaining_seconds()
    if remaining <= 0:
        tracker.time_budget_exceeded = True
        raise QwenAPIError("本次请求已达到模型时间预算")
    return min(60.0, remaining)


def set_provider_override(provider: Optional[str]):
    return _provider_override.set(provider)


def reset_provider_override(token) -> None:
    _provider_override.reset(token)


def effective_provider() -> str:
    return _provider_override.get() or get_default_provider()


def available_providers() -> List[Dict[str, str]]:
    providers = []
    if _get_config_value("AI_PROVIDER", "qwen").strip().lower() == "bailian-deepseek" and _get_env_key(KEY_NAMES):
        providers.append({"id": "bailian-deepseek", "name": "百炼 DeepSeek", "model":
                          _get_config_value("BAILIAN_DEEPSEEK_MODEL", "deepseek-v4.1-flash-1017")})
    if _get_env_key(KEY_NAMES):
        providers.append({"id": "qwen", "name": "通义千问", "model": _get_config_value("QWEN_MODEL", "qwen3.8-flash")})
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


def _qwen_endpoint_for_model(model: str) -> str:
    if model == "qwen3.8-flash":
        return QWEN_MULTIMODAL_ENDPOINT
    return QWEN_TEXT_ENDPOINT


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
    model: str = "qwen3.8-flash"
    base_url: str = QWEN_MULTIMODAL_ENDPOINT
    last_usage: Dict[str, Any] = field(default_factory=dict, init=False)

    def generate(self, prompt: str, system: Optional[str] = None, temperature: float = 0.2,
                 response_format: Optional[dict] = None) -> str:
        """
        Minimal text generation call.
        Returns the generated text (best-effort).
        """
        output_limit = _begin_model_call(prompt, system)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        # DashScope 通常使用 prompt / messages 之一。这里用 messages 形式更接近 chat。
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        multimodal = "multimodal-generation" in self.base_url
        if multimodal:
            messages = [{**message, "content": [{"text": message["content"]}]} for message in messages]

        payload = {
            "model": self.model,
            "input": {"messages": messages},
            "parameters": {"temperature": temperature},
        }
        if output_limit is not None:
            payload["parameters"]["max_tokens"] = output_limit
        if multimodal:
            payload["parameters"]["result_format"] = "message"
        if response_format is not None and not multimodal:
            payload.setdefault("parameters", {})
            payload["parameters"]["response_format"] = response_format

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.base_url, data=data, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=_model_request_timeout()) as resp:
                raw = resp.read().decode("utf-8")
        except Exception as e:
            tracker = _usage_tracker.get()
            if tracker is not None and tracker.remaining_seconds() <= 0:
                tracker.time_budget_exceeded = True
            raise QwenAPIError("模型接口请求失败") from e

        try:
            obj = json.loads(raw)
        except Exception:
            raise QwenAPIError("模型服务返回的数据不是有效 JSON")

        # best-effort parse
        if "output" not in obj:
            raise QwenAPIError("模型服务响应缺少 output 字段")

        output = obj["output"]
        # 常见字段：output.text 或 output.choices[0].message.content
        if isinstance(output, dict) and "text" in output and isinstance(output["text"], str):
            answer = output["text"].strip()
            self.last_usage = _usage_summary(obj.get("usage", output.get("usage")), prompt, system, answer)
            tracker = _usage_tracker.get()
            if tracker is not None:
                tracker.record(self.last_usage, self.model, "qwen")
            return answer

        if isinstance(output, dict) and "choices" in output and output["choices"]:
            msg = output["choices"][0].get("message", {})
            content = msg.get("content")
            if isinstance(content, str):
                answer = content.strip()
            elif isinstance(content, list):
                answer = "".join(
                    item if isinstance(item, str) else item.get("text", "")
                    for item in content
                    if isinstance(item, str) or (isinstance(item, dict) and isinstance(item.get("text"), str))
                ).strip()
            else:
                answer = ""
            if answer:
                self.last_usage = _usage_summary(obj.get("usage", output.get("usage")), prompt, system, answer)
                tracker = _usage_tracker.get()
                if tracker is not None:
                    tracker.record(self.last_usage, self.model, "qwen")
                return answer

        raise QwenAPIError("无法从模型服务响应中解析出文本内容")


@dataclass
class OpenAICompatibleClient:
    """Client for providers exposing the OpenAI Chat Completions protocol."""

    api_key: str
    model: str
    base_url: str
    last_usage: Dict[str, Any] = field(default_factory=dict, init=False)

    def generate(self, prompt: str, system: Optional[str] = None, temperature: float = 0.2,
                 response_format: Optional[dict] = None) -> str:
        output_limit = _begin_model_call(prompt, system)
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
        if output_limit is not None:
            payload["max_tokens"] = output_limit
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
            with urllib.request.urlopen(request, timeout=_model_request_timeout()) as response:
                result = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            tracker = _usage_tracker.get()
            if tracker is not None and tracker.remaining_seconds() <= 0:
                tracker.time_budget_exceeded = True
            raise QwenAPIError("兼容模型接口请求失败") from exc
        try:
            content = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise QwenAPIError("兼容模型接口响应格式异常") from exc
        if not isinstance(content, str):
            raise QwenAPIError("兼容模型接口未返回文本内容")
        answer = content.strip()
        self.last_usage = _usage_summary(result.get("usage"), prompt, system, answer)
        tracker = _usage_tracker.get()
        if tracker is not None:
            tracker.record(self.last_usage, self.model, urlsplit(self.base_url).hostname or "compatible")
        return answer


def _candidate_dotenv_paths() -> List[Path]:
    paths = [
        PROJECT_ROOT / ".env",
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


def get_config_value(name: str, default: str = "") -> str:
    """Read a non-secret model feature setting from process, Windows, or dotenv config."""
    return _get_config_value(name, default)


def get_qwen_client():
    provider = (_provider_override.get() or get_default_provider()).strip().lower()
    if provider == "bailian-deepseek":
        key = _get_env_key(KEY_NAMES)
        if not key:
            raise QwenAPIError("缺少百炼 API Key")
        return OpenAICompatibleClient(api_key=key,
            model=_get_config_value("BAILIAN_DEEPSEEK_MODEL", "deepseek-v4.1-flash-1017"),
            base_url=_normalize_chat_completions_url(_get_config_value(
                "BAILIAN_DEEPSEEK_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")))
    if provider in {"qwen", "dashscope"}:
        key = _get_env_key(KEY_NAMES)
        if not key:
            raise QwenAPIError("缺少 QWEN_API_KEY（也支持 DASHSCOPE_API_KEY 和 .env）")
        model = _get_config_value("QWEN_MODEL", "qwen3.8-flash")
        base_url = _get_config_value("QWEN_BASE_URL", _qwen_endpoint_for_model(model))
        return QwenClient(api_key=key, model=model, base_url=base_url)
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
