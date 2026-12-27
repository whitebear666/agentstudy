"""Fail when Git tracks local secrets or personal meal-planning data."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
_KEY_ASSIGNMENT = re.compile(
    r"\b(?:QWEN_API_KEY|DASHSCOPE_API_KEY|ALIYUN_API_KEY|AI_API_KEY|"
    r"OPENAI_API_KEY|DEEPSEEK_API_KEY|SILICONFLOW_API_KEY|api[_-]?key)\b"
    r"\s*[:=]\s*[\"']?([A-Za-z0-9_+/=-]{20,})",
    re.IGNORECASE,
)
_PLACEHOLDER_PREFIXES = ("YOUR_", "CHANGE_ME", "CHANGEME", "REPLACE_ME", "EXAMPLE_", "DUMMY_")


def is_private_path(path: str) -> bool:
    normalized = str(PurePosixPath(path))
    parts = PurePosixPath(normalized).parts
    name = parts[-1] if parts else ""
    if name == ".env" or name == ".qwen.env":
        return True
    if name.startswith(".env") and not name.endswith(".example"):
        return True
    if normalized == "data/pantry.json" or normalized == "data/custom_recipes.json":
        return True
    if normalized.startswith("data/user_") or normalized.startswith("output/"):
        return True
    if name == "pantry.json" or PurePosixPath(name).suffix.lower() in {".db", ".sqlite", ".pem", ".key"}:
        return True
    return False


def secret_line_numbers(content: str) -> list[int]:
    """Return line numbers only; never return or print a credential value."""
    matches = []
    for line_number, line in enumerate(content.splitlines(), start=1):
        match = _KEY_ASSIGNMENT.search(line)
        if match and not match.group(1).upper().startswith(_PLACEHOLDER_PREFIXES):
            matches.append(line_number)
    return matches


def main() -> int:
    result = subprocess.run(
        ["git", "ls-files", "-z"], capture_output=True, check=False, cwd=ROOT
    )
    if result.returncode:
        print("无法读取 Git 跟踪文件列表", file=sys.stderr)
        return 2
    tracked_paths = [path.decode("utf-8", errors="replace") for path in result.stdout.split(b"\0") if path]
    private_paths = [path for path in tracked_paths if is_private_path(path)]
    secret_locations = []
    for path in tracked_paths:
        if is_private_path(path):
            continue
        try:
            content = (ROOT / path).read_bytes()
        except OSError:
            continue
        if b"\0" in content or len(content) > 5 * 1024 * 1024:
            continue
        text = content.decode("utf-8", errors="ignore")
        secret_locations.extend((path, number) for number in secret_line_numbers(text))
    if private_paths or secret_locations:
        print("发现不应纳入版本控制的本地数据或密钥文件：", file=sys.stderr)
        for path in private_paths:
            print(f"- {path}", file=sys.stderr)
        for path, line_number in secret_locations:
            print(f"- {path}:{line_number}（疑似密钥，内容已隐藏）", file=sys.stderr)
        return 1
    print("仓库隐私检查通过：未跟踪本地密钥或个人数据文件，也未发现密钥字段")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
