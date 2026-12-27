import database
from scripts.rehearse_restore import rehearse


def test_restore_rehearsal_is_isolated(tmp_path, monkeypatch):
    target = tmp_path / "must-not-exist.db"
    monkeypatch.setattr(database, "DB_PATH", target)
    assert rehearse()["account_profile"] == "verified"
    assert database.DB_PATH == target
    assert not target.exists()
