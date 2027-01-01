"""v6.3.0 - higher Cap Rate, CoCR and IRR scoring ceilings, and the schema-v12 upgrade."""
import glob
import json
import sqlite3

from data import seeds
from data.store import DataStore, _V12_OLD_CAP_RATES, _V12_OLD_RAMPS

NEW = seeds.CONFIG_DEFAULTS["score_weights"]


def _old_db(tmp_path, **edits):
    path = str(tmp_path / "properties.db")
    doc = json.loads(json.dumps(NEW))
    doc["cap_rate_thresholds"] = {k: list(v) for k, v in _V12_OLD_CAP_RATES.items()}
    doc["thresholds"].update({k: list(v) for k, v in _V12_OLD_RAMPS.items()})
    doc["cap_rate_thresholds"].update(edits)
    doc["weights"]["CoCR"] = 0.2
    store = DataStore(properties_path=path)
    store.write_config("score_weights", doc)
    store.write_config("screener", {**seeds.CONFIG_DEFAULTS["screener"], "beo_display_cap": 0.9,
                                    "dscr_warning_uncovered": 1.0, "dscr_warning_thin": 1.2})
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 11"); conn.commit(); conn.close()
    return path, doc


def test_migration_raises_the_ceilings_after_a_backup(tmp_path):
    path, old = _old_db(tmp_path)
    store = DataStore(properties_path=path)
    doc = store.read_config("score_weights")
    assert doc["cap_rate_thresholds"] == NEW["cap_rate_thresholds"]
    assert (doc["thresholds"]["CoCR"], doc["thresholds"]["IRR"]) == ([0.0, 20.0], [6.0, 25.0])
    assert doc["weights"] == old["weights"]                          # nothing else touched
    assert store.read_config("underwriting")["cap_rate_risk_threshold_by_type"]["office"] == 13.5
    assert store.reanalysis_pending() is None                        # no properties to re-analyse
    backup, = glob.glob(str(tmp_path / "properties.backup-schema-v11-*.db"))
    conn = sqlite3.connect(backup)
    saved = json.loads(conn.execute(
        "SELECT json FROM config WHERE name='score_weights'").fetchone()[0])
    conn.close()
    assert saved == old


def test_the_removed_dscr_warning_leaves_no_settings_behind(tmp_path):
    path, _ = _old_db(tmp_path)
    assert DataStore(properties_path=path).read_config("screener") == {
        **seeds.CONFIG_DEFAULTS["screener"], "beo_display_cap": 0.9}


def test_stored_analyses_are_redone_once(tmp_path):
    """The points lost above the cap rate limit are stored with each analysis."""
    path, _ = _old_db(tmp_path)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 12"); conn.commit(); conn.close()
    DataStore(properties_path=path).save_property({"address": "1 A St", "city": "X"})
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 11"); conn.commit(); conn.close()
    assert "cap rate limit" in DataStore(properties_path=path).reanalysis_pending()


def test_a_pair_edited_in_settings_is_kept(tmp_path):
    path, _ = _old_db(tmp_path, office=[6.0, 9.0])
    ramps = DataStore(properties_path=path).read_config("score_weights")["cap_rate_thresholds"]
    assert ramps == {**NEW["cap_rate_thresholds"], "office": [6.0, 9.0]}
