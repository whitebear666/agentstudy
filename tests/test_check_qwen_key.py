from __future__ import annotations

import scripts.check_qwen_key as key_check


def test_check_reports_when_no_model_provider_is_available(monkeypatch, capsys):
    monkeypatch.setattr(key_check, "qwen_key_diagnostics", lambda: [])
    monkeypatch.setattr(key_check, "available_providers", lambda: [])

    assert key_check.main() == 1
    assert "本地规则功能" in capsys.readouterr().out


def test_check_accepts_a_configured_non_qwen_provider(monkeypatch, capsys):
    monkeypatch.setattr(key_check, "qwen_key_diagnostics", lambda: [])
    monkeypatch.setattr(
        key_check,
        "available_providers",
        lambda: [{"id": "deepseek", "name": "DeepSeek", "model": "model-x"}],
    )
    monkeypatch.setattr(key_check, "get_default_provider", lambda: "deepseek")
    monkeypatch.setattr(key_check, "get_qwen_client", lambda: object())

    assert key_check.main() == 0
    output = capsys.readouterr().out
    assert "DeepSeek" in output
    assert "真实 API 连通性" in output


def test_check_does_not_print_provider_exception_message(monkeypatch, capsys):
    monkeypatch.setattr(key_check, "qwen_key_diagnostics", lambda: [])
    monkeypatch.setattr(
        key_check,
        "available_providers",
        lambda: [{"id": "qwen", "name": "通义千问", "model": "qwen3.8-flash"}],
    )
    monkeypatch.setattr(key_check, "get_default_provider", lambda: "qwen")
    monkeypatch.setattr(
        key_check,
        "get_qwen_client",
        lambda: (_ for _ in ()).throw(RuntimeError("provider-secret-must-not-print")),
    )

    assert key_check.main() == 1
    output = capsys.readouterr().out
    assert "RuntimeError" in output
    assert "provider-secret-must-not-print" not in output
