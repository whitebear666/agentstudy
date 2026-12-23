from __future__ import annotations

import qwen_smoke_test
from llm_qwen import QwenAPIError


def test_smoke_test_reports_success(monkeypatch, capsys):
    class FakeClient:
        def generate(self, **_kwargs):
            return "这是模型回答。"

    monkeypatch.setattr(qwen_smoke_test, "get_qwen_client", lambda: FakeClient())

    assert qwen_smoke_test.main() == 0
    assert "模型 API 连通" in capsys.readouterr().out


def test_smoke_test_reports_safe_api_failure(monkeypatch, capsys):
    monkeypatch.setattr(
        qwen_smoke_test,
        "get_qwen_client",
        lambda: (_ for _ in ()).throw(QwenAPIError("HTTP request failed: HTTP Error 404")),
    )

    assert qwen_smoke_test.main() == 1
    assert "HTTP Error 404" in capsys.readouterr().out


def test_smoke_test_hides_unexpected_exception_message(monkeypatch, capsys):
    monkeypatch.setattr(
        qwen_smoke_test,
        "get_qwen_client",
        lambda: (_ for _ in ()).throw(RuntimeError("provider-secret")),
    )

    assert qwen_smoke_test.main() == 1
    output = capsys.readouterr().out
    assert "RuntimeError" in output
    assert "provider-secret" not in output
