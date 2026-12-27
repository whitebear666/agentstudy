from __future__ import annotations

import os
import sqlite3
import stat

import pytest

import database
from scripts import backup_database as backup_module
from scripts.backup_database import backup_database


def test_backup_restores_private_recipe_servings_and_cascade(tmp_path, monkeypatch):
    source = tmp_path / "live.db"
    snapshot = tmp_path / "snapshot.db"
    monkeypatch.setattr(database, "DB_PATH", source)
    database.initialize_database()
    user = database.create_user("backup@example.test", "hashed-password")
    database.save_recipe_servings(user["id"], "蒸蛋", 4)
    backup_database(source, snapshot)

    monkeypatch.setattr(database, "DB_PATH", snapshot)
    database.initialize_database()
    assert database.list_recipe_servings(user["id"]) == {"蒸蛋": 4}
    with database.connection_scope() as db:
        db.execute("DELETE FROM users WHERE id=?", (user["id"],))
    assert database.list_recipe_servings(user["id"]) == {}


def test_online_backup_includes_committed_wal_data_and_passes_integrity(tmp_path):
    source = tmp_path / "live.db"
    destination = tmp_path / "backup" / "snapshot.db"
    with sqlite3.connect(source) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE records (value TEXT NOT NULL)")
        db.execute("INSERT INTO records VALUES ('committed in wal')")

    backup_database(source, destination)

    with sqlite3.connect(destination) as db:
        assert db.execute("SELECT value FROM records").fetchone()[0] == "committed in wal"
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert not destination.with_name(destination.name + ".partial").exists()
    if os.name != "nt":
        assert stat.S_IMODE(destination.stat().st_mode) == 0o600


def test_backup_refuses_source_or_existing_target(tmp_path):
    source = tmp_path / "source.db"
    with sqlite3.connect(source):
        pass

    with pytest.raises(ValueError, match="不能与源数据库相同"):
        backup_database(source, source)
    target = tmp_path / "existing.db"
    target.touch()
    with pytest.raises(FileExistsError, match="已存在"):
        backup_database(source, target)


def test_backup_does_not_overwrite_target_created_during_copy(tmp_path, monkeypatch):
    source = tmp_path / "source.db"
    target = tmp_path / "raced.db"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE records (value TEXT NOT NULL)")
        db.execute("INSERT INTO records VALUES ('source')")

    link = backup_module.os.link

    def create_target_then_link(source_path, target_path):
        target.write_text("created by another process", encoding="utf-8")
        link(source_path, target_path)

    monkeypatch.setattr(backup_module.os, "link", create_target_then_link)

    with pytest.raises(FileExistsError):
        backup_database(source, target)

    assert target.read_text(encoding="utf-8") == "created by another process"
    assert not target.with_name(target.name + ".partial").exists()


def test_backup_preserves_preexisting_partial_file(tmp_path):
    source = tmp_path / "source.db"
    target = tmp_path / "snapshot.db"
    partial = target.with_name(target.name + ".partial")
    with sqlite3.connect(source):
        pass
    partial.write_text("keep this file", encoding="utf-8")

    with pytest.raises(FileExistsError):
        backup_database(source, target)

    assert partial.read_text(encoding="utf-8") == "keep this file"
