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
        "MEAL_AGENT_LLM_MENU_PROPOSAL",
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


def test_qwen_default_uses_current_low_cost_model(monkeypatch):
    _clear_model_configuration(monkeypatch)
    monkeypatch.setenv("QWEN_API_KEY", "test-key")

    client = llm_qwen.get_qwen_client()

    assert isinstance(client, llm_qwen.QwenClient)
    assert client.model == "qwen3.8-flash"
    assert client.base_url == llm_qwen.QWEN_MULTIMODAL_ENDPOINT


def test_bailian_deepseek_is_explicitly_selected(monkeypatch):
    _clear_model_configuration(monkeypatch)
    monkeypatch.setenv("QWEN_API_KEY", "test-key")
    monkeypatch.setenv("AI_PROVIDER", "bailian-deepseek")
    client = llm_qwen.get_qwen_client()
    assert isinstance(client, llm_qwen.OpenAICompatibleClient)
    assert client.model == "deepseek-v4.1-flash-1017"
    assert client.base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    assert llm_qwen.get_default_provider() == "bailian-deepseek"


def test_evaluation_identity_uses_provider_override(monkeypatch):
    from eval.run_eval import model_identity

    _clear_model_configuration(monkeypatch)
    monkeypatch.setenv("QWEN_API_KEY", "test-key")
    token = llm_qwen.set_provider_override("bailian-deepseek")
    try:
        identity = model_identity("graph-model")
        assert identity["provider"] == "bailian-deepseek"
        assert identity["model"] == "deepseek-v4.1-flash-1017"
    finally:
        llm_qwen.reset_provider_override(token)


def test_qwen_text_model_keeps_text_generation_endpoint(monkeypatch):
    _clear_model_configuration(monkeypatch)
    monkeypatch.setenv("QWEN_API_KEY", "test-key")
    monkeypatch.setenv("QWEN_MODEL", "qwen-plus")

    client = llm_qwen.get_qwen_client()

    assert client.model == "qwen-plus"
    assert client.base_url == llm_qwen.QWEN_TEXT_ENDPOINT


def test_qwen_base_url_can_target_a_workspace_endpoint(monkeypatch):
    _clear_model_configuration(monkeypatch)
    monkeypatch.setenv("QWEN_API_KEY", "test-key")
    monkeypatch.setenv("QWEN_BASE_URL", "https://workspace.example.test/generation")

    client = llm_qwen.get_qwen_client()

    assert client.base_url == "https://workspace.example.test/generation"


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


def test_non_secret_feature_config_is_read_from_project_dotenv(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_qwen, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(llm_qwen, "_read_windows_env_key", lambda _names: None)
    monkeypatch.delenv("MEAL_AGENT_LLM_MENU_PROPOSAL", raising=False)
    (tmp_path / ".env").write_text("MEAL_AGENT_LLM_MENU_PROPOSAL=1\n", encoding="utf-8")

    assert llm_qwen.get_config_value("MEAL_AGENT_LLM_MENU_PROPOSAL", "0") == "1"


def test_dotenv_lookup_ignores_unrelated_working_directory(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    launch_dir = tmp_path / "other"
    home_dir = tmp_path / "home"
    project_root.mkdir()
    launch_dir.mkdir()
    home_dir.mkdir()
    (launch_dir / ".env").write_text("QWEN_API_KEY=wrong-project-key\n", encoding="utf-8")
    monkeypatch.setattr(llm_qwen, "PROJECT_ROOT", project_root)
    monkeypatch.setattr(llm_qwen.Path, "home", lambda: home_dir)
    monkeypatch.chdir(launch_dir)

    assert llm_qwen._read_dotenv_key(["QWEN_API_KEY"]) is None
    assert launch_dir / ".env" not in llm_qwen._candidate_dotenv_paths()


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


def test_compatible_client_exposes_provider_token_usage(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"answer"}}],"usage":{"prompt_tokens":12,"completion_tokens":4,"total_tokens":16}}'

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    client = llm_qwen.OpenAICompatibleClient("secret", "model", "https://provider.test/chat/completions")
    assert client.generate("question") == "answer"
    assert client.last_usage == {
        "input_tokens": 12, "output_tokens": 4, "total_tokens": 16, "source": "provider",
    }


def test_qwen_client_exposes_provider_token_usage(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"output":{"text":"answer"},"usage":{"input_tokens":20,"output_tokens":5}}'

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    client = llm_qwen.QwenClient("secret")
    assert client.generate("question") == "answer"
    assert client.last_usage == {
        "input_tokens": 20, "output_tokens": 5, "total_tokens": 25, "source": "provider",
    }


def test_qwen_client_extracts_multimodal_text_blocks_without_reasoning(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps({
                "output": {"choices": [{"message": {
                    "content": [{"text": "最终回复。"}],
                    "reasoning_content": "不应暴露的推理过程",
                }}]},
                "usage": {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16},
            }, ensure_ascii=False).encode("utf-8")

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    client = llm_qwen.QwenClient("secret")

    assert client.generate("question") == "最终回复。"


def test_multimodal_endpoint_omits_text_only_response_format(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"output":{"text":"ok"}}'

    def open_request(request, **kwargs):
        captured.update(json.loads(request.data))
        return Response()

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", open_request)
    client = llm_qwen.QwenClient("secret", base_url=llm_qwen.QWEN_MULTIMODAL_ENDPOINT)
    assert client.generate("question", system="instructions", response_format={"type": "json_object"}) == "ok"
    assert "response_format" not in captured["parameters"]
    assert captured["parameters"]["result_format"] == "message"
    assert captured["input"]["messages"] == [
        {"role": "system", "content": [{"text": "instructions"}]},
        {"role": "user", "content": [{"text": "question"}]},
    ]


@pytest.mark.parametrize("body", [
    b'{"output":{"choices":[{"message":{"content":[{"image":"private-response-data"}]}}]}}',
    b"provider internal body that must not be copied to errors",
])
def test_qwen_client_parse_errors_do_not_include_provider_response(monkeypatch, body):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return body

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    client = llm_qwen.QwenClient("secret")

    with pytest.raises(llm_qwen.QwenAPIError) as error:
        client.generate("question")

    assert "private-response-data" not in str(error.value)
    assert "provider internal body" not in str(error.value)


def test_qwen_client_sends_remaining_request_budget_as_output_limit(monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"output":{"text":"answer"},"usage":{"input_tokens":5,"output_tokens":2}}'

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", fake_urlopen)
    client = llm_qwen.QwenClient("secret")
    with llm_qwen.track_model_usage(512):
        assert client.generate("short") == "answer"
    assert captured["payload"]["parameters"]["max_tokens"] == 508


def test_token_estimate_is_explicitly_marked_when_provider_omits_usage():
    usage = llm_qwen._usage_summary(None, "你好", "系统", "回答")
    assert usage["source"] == "estimated_utf8"
    assert usage["total_tokens"] > 0
    assert llm_qwen._estimate_tokens("a" * 100) == 75
    assert llm_qwen._estimate_tokens("中" * 10) == 23


def test_compatible_response_error_does_not_expose_provider_body(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"unexpected":"private provider content"}'

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", lambda *_a, **_k: Response())
    client = llm_qwen.OpenAICompatibleClient("secret", "model", "https://provider.test/chat/completions")
    with pytest.raises(llm_qwen.QwenAPIError) as error:
        client.generate("question")
    assert "private provider content" not in str(error.value)


def test_request_cost_is_optional_and_only_uses_provider_usage(monkeypatch):
    tracker = llm_qwen.ModelUsageTracker(512)
    tracker.record({"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200, "source": "provider"}, "model-x", "provider-a")
    monkeypatch.setenv("MODEL_INPUT_USD_PER_MILLION_TOKENS", "2")
    monkeypatch.setenv("MODEL_OUTPUT_USD_PER_MILLION_TOKENS", "8")
    assert tracker.summary()["estimated_cost_usd"] == 0.0036
    tracker.record({"input_tokens": 100, "output_tokens": 20, "total_tokens": 120, "source": "provider"}, "model-x", "provider-b")
    assert "estimated_cost_usd" not in tracker.summary()

    estimated = llm_qwen.ModelUsageTracker(512)
    estimated.record({"input_tokens": None, "output_tokens": None, "total_tokens": 1200, "source": "estimated_utf8"}, "model-x", "provider-a")
    assert "estimated_cost_usd" not in estimated.summary()

    monkeypatch.setenv("MODEL_INPUT_USD_PER_MILLION_TOKENS", "-1")
    assert "estimated_cost_usd" not in tracker.summary()


def test_request_budget_aggregates_provider_usage_and_blocks_later_calls(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"answer"}}],"usage":{"prompt_tokens":300,"completion_tokens":220,"total_tokens":520}}'

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    client = llm_qwen.OpenAICompatibleClient("secret", "model", "https://provider.test/chat/completions")
    requests = []
    original = llm_qwen.urllib.request.urlopen

    def capture(request, timeout):
        requests.append(json.loads(request.data.decode("utf-8")))
        return original(request, timeout)

    monkeypatch.setattr(llm_qwen.urllib.request, "urlopen", capture)
    with llm_qwen.track_model_usage(512) as tracker:
        client.generate("short")
        assert requests[0]["max_tokens"] == 508
        assert tracker.summary() == {
            "calls": 1, "input_tokens": 300, "output_tokens": 220, "total_tokens": 520,
            "models": ["model"], "providers": ["provider.test"], "source": "provider",
            "budget_tokens": 512, "budget_exceeded": True,
            "elapsed_seconds": tracker.summary()["elapsed_seconds"], "time_budget_seconds": 120.0,
            "time_budget_exceeded": False,
        }
        with pytest.raises(llm_qwen.QwenAPIError, match="token"):
            client.generate("next call")
        assert tracker.summary()["calls"] == 1


def test_request_time_budget_stops_model_call():
    with llm_qwen.track_model_usage(512, budget_seconds=1) as active:
        active.started_at -= 2
        client = llm_qwen.OpenAICompatibleClient("secret", "model", "https://provider.test/chat/completions")
        with pytest.raises(llm_qwen.QwenAPIError, match="时间预算"):
            client.generate("short")
        assert active.summary()["time_budget_exceeded"] is True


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
