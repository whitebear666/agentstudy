"""Tests for server-side provider selection and the OpenAI-compatible adapter."""

from __future__ import annotations

import json

import pytest

import llm_qwen


def _clear_model_configuration(monkeypatch):
    monkeypatch.setattr(llm_qwen, "_read_windows_env_key", lambda _names: None)
    monkeypatch.setattr(llm_qwen, "_read_dotenv_key", lambda _names: None)
    names = [
        "AI_PROVIDER", "AI_API_KEY", "AI_BASE_URL", "AI_MODEL", "AI_PROVIDER_NAME",
        "QWEN_API_KEY", "QWEN_MODEL", "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL",
        "SILICONFLOW_API_KEY", "SILICONFLOW_BASE_URL", "SILICONFLOW_MODEL",
        "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL",
    ]
    for name in names:
        monkeypatch.delenv(name, raising=False)


def test_selects_openai_compatible_provider_without_exposing_key(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "deepseek")
    monkeypatch.setenv("AI_API_KEY", "server-secret")
    monkeypatch.setenv("AI_BASE_URL", "https://api.example.test/v1")
    monkeypatch.setenv("AI_MODEL", "model-x")
    client = llm_qwen.get_qwen_client()
    assert isinstance(client, llm_qwen.OpenAICompatibleClient)
    assert client.base_url == "https://api.example.test/v1/chat/completions"
    assert client.model == "model-x"


def test_compatible_provider_is_discovered_from_project_dotenv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(llm_qwen, "PROJECT_ROOT", tmp_path)
    for name in ("AI_PROVIDER", "AI_API_KEY", "AI_BASE_URL", "AI_MODEL", "AI_PROVIDER_NAME"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text(
        "AI_PROVIDER=openai-compatible\n"
        "AI_API_KEY=dotenv-secret\n"
        "AI_BASE_URL=https://provider.example.test/v1\n"
        "AI_MODEL=dotenv-model\n"
        "AI_PROVIDER_NAME=测试模型\n",
        encoding="utf-8",
    )

    providers = llm_qwen.available_providers()
    client = llm_qwen.get_qwen_client()

    assert providers == [{"id": "openai-compatible", "name": "测试模型", "model": "dotenv-model"}]
    assert isinstance(client, llm_qwen.OpenAICompatibleClient)
    assert client.base_url == "https://provider.example.test/v1/chat/completions"


def test_placeholder_key_is_not_offered_or_used(monkeypatch):
    monkeypatch.setattr(llm_qwen, "_read_windows_env_key", lambda _names: None)
    monkeypatch.setattr(llm_qwen, "_read_dotenv_key", lambda _names: None)
    monkeypatch.setenv("AI_PROVIDER", "qwen")
    monkeypatch.setenv("QWEN_API_KEY", "YOUR_API_KEY_HERE")
    monkeypatch.setenv("AI_API_KEY", "YOUR_PROVIDER_API_KEY")
    monkeypatch.setenv("AI_BASE_URL", "https://provider.example.test/v1")
    monkeypatch.setenv("AI_MODEL", "model-x")
    assert llm_qwen.available_providers() == []
    with pytest.raises(llm_qwen.QwenAPIError):
        llm_qwen.get_qwen_client()


def test_request_provider_context_overrides_global_default(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai-compatible")
    monkeypatch.setenv("QWEN_API_KEY", "qwen-secret")
    monkeypatch.setenv("QWEN_MODEL", "qwen-test")
    token = llm_qwen.set_provider_override("qwen")
    try:
        client = llm_qwen.get_qwen_client()
    finally:
        llm_qwen.reset_provider_override(token)
    assert isinstance(client, llm_qwen.QwenClient)
    assert client.model == "qwen-test"


def test_lists_and_selects_multiple_independently_configured_models(monkeypatch):
    _clear_model_configuration(monkeypatch)
    monkeypatch.setenv("AI_PROVIDER", "qwen")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-secret")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://deepseek.example.test/v1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-model")
    monkeypatch.setenv("SILICONFLOW_API_KEY", "silicon-secret")
    monkeypatch.setenv("SILICONFLOW_BASE_URL", "https://silicon.example.test/v1/chat/completions")
    monkeypatch.setenv("SILICONFLOW_MODEL", "silicon-model")

    providers = llm_qwen.available_providers()
    assert [provider["id"] for provider in providers] == ["deepseek", "siliconflow"]
    assert "deepseek-secret" not in str(providers)
    assert "silicon-secret" not in str(providers)

    for provider_id, model, base_url in (
        ("deepseek", "deepseek-model", "https://deepseek.example.test/v1/chat/completions"),
        ("siliconflow", "silicon-model", "https://silicon.example.test/v1/chat/completions"),
    ):
        token = llm_qwen.set_provider_override(provider_id)
        try:
            client = llm_qwen.get_qwen_client()
        finally:
            llm_qwen.reset_provider_override(token)
        assert isinstance(client, llm_qwen.OpenAICompatibleClient)
        assert client.model == model
        assert client.base_url == base_url


def test_default_falls_back_to_only_configured_provider(monkeypatch):
    _clear_model_configuration(monkeypatch)
    monkeypatch.setenv("AI_PROVIDER", "qwen")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-secret")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://deepseek.example.test/v1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-model")

    assert llm_qwen.get_default_provider() == "deepseek"
    assert isinstance(llm_qwen.get_qwen_client(), llm_qwen.OpenAICompatibleClient)


def test_compatible_client_sends_chat_payload_and_parses_result(monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"  {\\\"ok\\\":true}  "}}]}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", fake_urlopen)
    client = llm_qwen.OpenAICompatibleClient(
        api_key="secret", model="model-x", base_url="https://provider.test/chat/completions"
    )
    assert client.generate("你好", system="只返回JSON", temperature=0, response_format={"type": "json_object"}) == '{"ok":true}'
    assert captured["payload"]["messages"] == [
        {"role": "system", "content": "只返回JSON"},
        {"role": "user", "content": "你好"},
    ]
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    assert captured["timeout"] == 60


@pytest.mark.parametrize("missing", ["AI_API_KEY", "AI_BASE_URL", "AI_MODEL"])
def test_compatible_provider_requires_complete_configuration(monkeypatch, missing):
    _clear_model_configuration(monkeypatch)
    monkeypatch.setenv("AI_PROVIDER", "openai-compatible")
    for name, value in {
        "AI_API_KEY": "secret",
        "AI_BASE_URL": "https://provider.test/v1",
        "AI_MODEL": "model-x",
    }.items():
        monkeypatch.setenv(name, "" if name == missing else value)
    with pytest.raises(llm_qwen.QwenAPIError):
        llm_qwen.get_qwen_client()
