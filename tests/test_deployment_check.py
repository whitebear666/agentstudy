from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

import scripts.check_deployment as deployment_check


def _fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(deployment_check, "ROOT", tmp_path)
    (tmp_path / "frontend" / "dist").mkdir(parents=True)
    (tmp_path / "frontend" / "dist" / "index.html").write_text("ok", encoding="utf-8")
    db = tmp_path / "test.db"
    sqlite3.connect(db).close()
    if os.name != "nt":
        db.chmod(0o600)
    return db


def test_production_check_rejects_insecure_cookie_config(tmp_path, monkeypatch):
    db = _fixture(tmp_path, monkeypatch)
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    monkeypatch.setenv("MEAL_AGENT_ALLOWED_ORIGINS", "https://meals.example.test")
    with pytest.raises(RuntimeError, match="COOKIE_SECURE"):
        deployment_check.check(True, "http://127.0.0.1:8000", db)


def test_production_check_requires_https_origins(tmp_path, monkeypatch):
    db = _fixture(tmp_path, monkeypatch)
    monkeypatch.setenv("COOKIE_SECURE", "1")
    monkeypatch.setenv("MEAL_AGENT_ALLOWED_ORIGINS", "http://meals.example.test")
    with pytest.raises(RuntimeError, match="HTTPS"):
        deployment_check.check(True, "http://127.0.0.1:8000", db)


def test_production_check_rejects_world_readable_database(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("POSIX 文件权限只在 Linux 上检查")
    db = _fixture(tmp_path, monkeypatch)
    db.chmod(0o644)
    monkeypatch.setenv("COOKIE_SECURE", "1")
    monkeypatch.setenv("MEAL_AGENT_ALLOWED_ORIGINS", "https://meals.example.test")

    with pytest.raises(RuntimeError, match="仅所有者可访问"):
        deployment_check.check(True, "http://127.0.0.1:8000", db)


@pytest.mark.parametrize("suffix", ["-wal", "-shm"])
def test_production_check_rejects_world_readable_sqlite_sidecars(tmp_path, monkeypatch, suffix):
    if os.name == "nt":
        pytest.skip("POSIX 文件权限只在 Linux 上检查")
    db = _fixture(tmp_path, monkeypatch)
    sidecar = Path(f"{db}{suffix}")
    sidecar.write_bytes(b"not opened because permissions are checked first")
    sidecar.chmod(0o644)
    monkeypatch.setenv("COOKIE_SECURE", "1")
    monkeypatch.setenv("MEAL_AGENT_ALLOWED_ORIGINS", "https://meals.example.test")

    with pytest.raises(RuntimeError, match="WAL/SHM 文件权限"):
        deployment_check.check(True, "http://127.0.0.1:8000", db)


@pytest.mark.parametrize("origin", [
    "https://",
    "https://*",
    "https://meals.example.test/path",
    "https://user@meals.example.test",
    "https://meals.example.test:99999",
])
def test_production_check_rejects_malformed_https_origins(tmp_path, monkeypatch, origin):
    db = _fixture(tmp_path, monkeypatch)
    monkeypatch.setenv("COOKIE_SECURE", "1")
    monkeypatch.setenv("MEAL_AGENT_ALLOWED_ORIGINS", origin)
    with pytest.raises(RuntimeError, match="HTTPS"):
        deployment_check.check(True, "http://127.0.0.1:8000", db)


def test_production_check_accepts_https_host_and_port(tmp_path, monkeypatch):
    db = _fixture(tmp_path, monkeypatch)
    monkeypatch.setenv("COOKIE_SECURE", "1")
    monkeypatch.setenv("MEAL_AGENT_ALLOWED_ORIGINS", "https://meals.example.test:8443")
    monkeypatch.setattr(deployment_check, "urlopen", lambda *args, **kwargs: _FakeResponse(200))

    with pytest.raises(RuntimeError, match="匿名 API 请求应返回 401"):
        deployment_check.check(True, "http://127.0.0.1:8000", db)


class _FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


@pytest.mark.parametrize("origin", ["http://example.test", "https://*", "https://example.test/path"])
def test_public_check_requires_https_origin(origin):
    with pytest.raises(RuntimeError, match="HTTPS"):
        deployment_check.check_public_origin(origin)


def test_public_check_validates_page_and_api(monkeypatch):
    from urllib.error import HTTPError

    class Opener:
        def open(self, url, timeout):
            if url.endswith("/api/state"):
                raise HTTPError(url, 401, "Unauthorized", {}, None)
            response = _FakeResponse(200)
            response.headers = {"Content-Type": "application/json" if url.endswith("/api/health") else "text/html"}
            return response

    monkeypatch.setattr(deployment_check, "build_opener", lambda *_args: Opener())
    deployment_check.check_public_origin("https://example.test")


def test_public_check_rejects_non_html(monkeypatch):
    class Opener:
        def open(self, *_args, **_kwargs):
            response = _FakeResponse(200)
            response.headers = {"Content-Type": "application/json"}
            return response

    monkeypatch.setattr(deployment_check, "build_opener", lambda *_args: Opener())
    with pytest.raises(RuntimeError, match="首页"):
        deployment_check.check_public_origin("https://example.test")


def test_deployment_check_opens_database_with_uri_special_characters(tmp_path, monkeypatch):
    root = tmp_path / "project #1"
    db = root / "instance" / "meal#agent%.db"
    db.parent.mkdir(parents=True)
    sqlite3.connect(db).close()
    (root / "frontend" / "dist").mkdir(parents=True)
    (root / "frontend" / "dist" / "index.html").write_text("ok", encoding="utf-8")
    monkeypatch.setattr(deployment_check, "ROOT", root)

    def fake_urlopen(request, timeout=5):
        url = request if isinstance(request, str) else request.full_url
        return _FakeResponse(200 if url.endswith("/api/health") else 401)

    monkeypatch.setattr(deployment_check, "urlopen", fake_urlopen)
    deployment_check.check(False, "http://127.0.0.1:8000", db)
