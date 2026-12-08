"""
v5.11.0 — the database is backed up before any schema migration.

Migrations rewrite user data in place and the database is the only copy of it, so an
upgrade must never be the first thing to touch the file. DataStore writes a complete,
verified copy beside the database before the first pending step runs, and refuses the
upgrade (changing nothing) if that copy cannot be written.
"""
import glob
import json
import os
import sqlite3

import pytest

from data.store import DataStore


def _record(address="1 Main St", ratio=0.40):
    return {"address": address, "listing_date": "2026-01-01", "status": "active",
            "city": "Ottawa", "province": "ON", "property_type": "Hotel",
            "asking_price": 500_000, "expense_ratio": ratio, "notes": "keep me"}


def _set_version(path, version):
    conn = sqlite3.connect(path)
    conn.execute(f"PRAGMA user_version = {int(version)}")
    conn.commit(); conn.close()


def _legacy_db(tmp_path, records, version=7):
    """A database as an earlier release left it: data present, older schema version."""
    path = str(tmp_path / "properties.db")
    s = DataStore(properties_path=path)
    for r in records:
        s.save_property(r)
    for f in _backups(tmp_path):          # creating the fixture must leave no backup behind
        os.remove(f)
    _set_version(path, version)
    return path


def _backups(tmp_path):
    return sorted(glob.glob(str(tmp_path / "properties.backup-schema-v*.db")))


def _rows(path):
    conn = sqlite3.connect(path)
    try:
        return [json.loads(d) for (d,) in conn.execute("SELECT data FROM properties ORDER BY id")]
    finally:
        conn.close()


class TestBackupBeforeMigration:
    def test_backup_is_written_before_the_upgrade(self, tmp_path):
        path = _legacy_db(tmp_path, [_record("A"), _record("B", 0.45)])
        s = DataStore(properties_path=path)
        s.load_properties()
        backups = _backups(tmp_path)
        assert len(backups) == 1
        assert s.migration_backup == backups[0]
        assert "backup-schema-v7-" in os.path.basename(backups[0])

    def test_backup_holds_the_data_as_it_was_before_the_migration(self, tmp_path):
        path = _legacy_db(tmp_path, [_record("A"), _record("B", 0.45)])
        DataStore(properties_path=path).load_properties()
        # The live file was migrated (v8 clears the stored ratio)…
        assert [r["expense_ratio"] for r in _rows(path)] == [None, None]
        # …and the backup still has every record exactly as it was.
        assert _rows(_backups(tmp_path)[0]) == [_record("A"), _record("B", 0.45)]

    def test_backup_keeps_the_old_schema_version_and_is_a_valid_database(self, tmp_path):
        path = _legacy_db(tmp_path, [_record()])
        DataStore(properties_path=path).load_properties()
        conn = sqlite3.connect(_backups(tmp_path)[0])
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 7
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            conn.close()

    def test_restoring_the_backup_brings_the_data_back(self, tmp_path):
        path = _legacy_db(tmp_path, [_record("A")])
        DataStore(properties_path=path).load_properties()
        backup = _backups(tmp_path)[0]
        os.replace(backup, path)
        assert _rows(path) == [_record("A")]

    def test_backup_also_covers_settings_and_rates(self, tmp_path):
        path = str(tmp_path / "properties.db")
        s = DataStore(properties_path=path)
        s.write_config("financing", {"hold_years": 25, "marker": "mine"})
        s.save_commercial_rates("Ottawa", "ON", {"Office": 21.5})
        _set_version(path, 7)
        DataStore(properties_path=path).load_properties()
        conn = sqlite3.connect(_backups(tmp_path)[0])
        try:
            cfg = json.loads(conn.execute(
                "SELECT json FROM config WHERE name = 'financing'").fetchone()[0])
            rate = conn.execute(
                "SELECT rate FROM commercial_rents WHERE city_key = 'ottawa'").fetchone()[0]
        finally:
            conn.close()
        assert cfg["marker"] == "mine" and rate == 21.5

    def test_no_backup_for_a_brand_new_database(self, tmp_path):
        s = DataStore(properties_path=str(tmp_path / "properties.db"))
        assert s.load_properties() == []
        assert _backups(tmp_path) == [] and s.migration_backup is None

    def test_no_backup_when_already_up_to_date(self, tmp_path):
        path = _legacy_db(tmp_path, [_record()])
        DataStore(properties_path=path).load_properties()
        assert len(_backups(tmp_path)) == 1
        s = DataStore(properties_path=path)          # second start: nothing pending
        s.load_properties(); s.save_property(_record("C"))
        assert len(_backups(tmp_path)) == 1 and s.migration_backup is None

    def test_one_backup_per_upgrade_however_many_connections_follow(self, tmp_path):
        path = _legacy_db(tmp_path, [_record()])
        s = DataStore(properties_path=path)
        for _ in range(5):
            s.load_properties()
        assert len(_backups(tmp_path)) == 1

    def test_an_earlier_backup_is_never_overwritten(self, tmp_path):
        path = _legacy_db(tmp_path, [_record("A")])
        DataStore(properties_path=path).load_properties()
        first = _backups(tmp_path)[0]
        first_bytes = open(first, "rb").read()
        _set_version(path, 7)                         # a second upgrade, same second or not
        DataStore(properties_path=path).load_properties()
        assert len(_backups(tmp_path)) == 2
        assert open(first, "rb").read() == first_bytes

    def test_older_schema_versions_are_backed_up_too(self, tmp_path):
        path = _legacy_db(tmp_path, [_record()], version=3)
        DataStore(properties_path=path).load_properties()
        assert "backup-schema-v3-" in os.path.basename(_backups(tmp_path)[0])


class TestUpgradeRefusedWithoutBackup:
    @pytest.fixture
    def failing_backup(self, monkeypatch):
        """Make the copy fail the way a full disk / read-only folder does."""
        real_connect = sqlite3.connect

        def connect(target, *a, **kw):
            if "backup-schema-v" in str(target):
                raise sqlite3.OperationalError("unable to open database file")
            return real_connect(target, *a, **kw)
        monkeypatch.setattr("data.store.sqlite3.connect", connect)

    def test_upgrade_is_refused(self, tmp_path, failing_backup):
        path = _legacy_db(tmp_path, [_record()])
        with pytest.raises(DataStore.MigrationBackupError) as err:
            DataStore(properties_path=path).load_properties()
        assert "No data was changed" in str(err.value)

    def test_nothing_is_migrated_when_refused(self, tmp_path, failing_backup, monkeypatch):
        path = _legacy_db(tmp_path, [_record("A")])
        with pytest.raises(DataStore.MigrationBackupError):
            DataStore(properties_path=path).load_properties()
        monkeypatch.undo()
        assert _rows(path) == [_record("A")]          # the stored ratio is still there
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 7
            assert conn.execute(
                "SELECT COUNT(*) FROM meta WHERE key = 'reanalysis_pending'").fetchone()[0] == 0
        finally:
            conn.close()

    def test_no_partial_backup_is_left_behind(self, tmp_path, monkeypatch):
        path = _legacy_db(tmp_path, [_record()])

        def boom(self, dest, *a, **kw):
            raise sqlite3.OperationalError("database or disk is full")
        real_connect = sqlite3.connect

        class _Conn(sqlite3.Connection):
            backup = boom

        def connect(target, *a, **kw):
            if "backup-schema-v" in str(target):
                return real_connect(target, *a, **kw)
            return real_connect(target, *a, factory=_Conn, **kw)
        monkeypatch.setattr("data.store.sqlite3.connect", connect)
        with pytest.raises(DataStore.MigrationBackupError):
            DataStore(properties_path=path).load_properties()
        assert _backups(tmp_path) == []

    def test_the_upgrade_goes_through_once_the_backup_can_be_written(
            self, tmp_path, failing_backup, monkeypatch):
        path = _legacy_db(tmp_path, [_record("A")])
        with pytest.raises(DataStore.MigrationBackupError):
            DataStore(properties_path=path).load_properties()
        monkeypatch.undo()
        s = DataStore(properties_path=path)
        assert s.load_properties()[0]["expense_ratio"] is None
        assert len(_backups(tmp_path)) == 1 and s.migration_backup
