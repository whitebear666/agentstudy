import database
from scripts.rehearse_upgrade import rehearse


def test_upgrade_rehearsal_restores_database_configuration(tmp_path, monkeypatch):
    target = tmp_path / "must-not-be-created.db"
    monkeypatch.setattr(database, "DB_PATH", target)
    result = rehearse()
    assert result["migration"] == result["rollback"] == "verified"
    assert database.DB_PATH == target
    assert not target.exists()
