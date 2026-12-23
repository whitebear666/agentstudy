from __future__ import annotations

import sqlite3

import pytest

from scripts.backup_database import backup_database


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
