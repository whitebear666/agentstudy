"""真实 HTTP 进程重启，使用临时数据库和合成账号。"""

import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from urllib.error import URLError
from urllib.request import Request, urlopen

import database
from tools import ROOT


def request(base, path, method="GET", payload=None, cookie=None):
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    data = json.dumps(payload).encode() if payload is not None else None
    with urlopen(Request(base + path, data=data, headers=headers, method=method), timeout=10) as response:
        return json.load(response), response.headers


@contextmanager
def server(db_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {**os.environ, "MEAL_AGENT_DB": str(db_path), "COOKIE_SECURE": "0",
           "MEAL_AGENT_LLM_MENU_PROPOSAL": "0"}
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "api_server:app", "--host", "127.0.0.1",
                                "--port", str(port), "--log-level", "error"], cwd=ROOT, env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and process.poll() is None:
            try:
                request(base, "/api/health")
                break
            except (URLError, OSError):
                time.sleep(0.1)
        else:
            raise RuntimeError("临时 API 启动失败")
        yield base
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def test_http_session_and_preferences_survive_process_restart(tmp_path, monkeypatch):
    db_path = tmp_path / "meal.db"
    with server(db_path) as base:
        user, headers = request(base, "/api/auth/register", "POST",
                                {"email": "restart@example.test", "password": "synthetic-password"})
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        request(base, "/api/profile", "PUT", {"profile": {"cuisine": "家常"}}, cookie)

    monkeypatch.setattr(database, "DB_PATH", db_path)
    database.save_agent_session(user["user"]["id"], {"people": 4, "avoid": ["香菜"]}, ["people", "avoid"])
    assert database.load_agent_session(user["user"]["id"])["prefs"]["people"] == 4
    with server(db_path) as base:
        restored, _ = request(base, "/api/auth/me", cookie=cookie)
        profile, _ = request(base, "/api/profile", cookie=cookie)
        assert restored == user
        assert profile["profile"]["cuisine"] == "家常"
        reply, _ = request(base, "/api/chat", "POST", {"message": "查看偏好"}, cookie)
        prefs = json.loads(reply["reply"].split("\n", 1)[1])
        assert prefs["people"] == 4
        assert prefs["avoid"] == ["香菜"]
    assert database.load_agent_session(user["user"]["id"])["prefs"]["people"] == 4
