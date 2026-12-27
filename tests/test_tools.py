from __future__ import annotations

import json

from tools import ReadJsonTool, WriteJsonTool, WriteTextTool


def test_project_file_tools_resolve_relative_paths_from_project_root(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    other_directory = tmp_path / "elsewhere"
    project_root.mkdir()
    other_directory.mkdir()
    monkeypatch.setattr("tools.ROOT", project_root)
    monkeypatch.chdir(other_directory)

    WriteTextTool().run("output/nested/note.txt", "project-root output")
    WriteJsonTool().run("data/settings.json", {"enabled": True})

    assert (project_root / "output/nested/note.txt").read_text(encoding="utf-8") == "project-root output"
    assert json.loads((project_root / "data/settings.json").read_text(encoding="utf-8")) == {"enabled": True}
    assert not (other_directory / "output").exists()
    assert ReadJsonTool().run("data/settings.json") == {"enabled": True}
