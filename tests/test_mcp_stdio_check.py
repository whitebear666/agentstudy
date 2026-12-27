from __future__ import annotations

import sys

from scripts import check_mcp_stdio


def test_stdio_check_uses_current_interpreter_by_default(monkeypatch):
    monkeypatch.delenv("PYTHON", raising=False)
    monkeypatch.setattr(sys, "executable", "C:/project/.venv/Scripts/python.exe")

    assert check_mcp_stdio._server_parameters().command == "C:/project/.venv/Scripts/python.exe"


def test_stdio_check_allows_explicit_interpreter_override(monkeypatch):
    monkeypatch.setenv("PYTHON", "C:/custom/python.exe")

    assert check_mcp_stdio._server_parameters().command == "C:/custom/python.exe"
