"""Score change log (v5.8.0).

A property's score is derived (recomputed on every view), so changes are caught by
sweeps: each sweep compares against the last-known score per property and logs a row
when it moved. Covered:
  * history_logic.normalize_score / diff_scores — the pure comparison
  * DataStore.record_scores / load_score_log — baseline, change, no-op, unscored moves,
    partial sweeps, schema upgrade from v6
  * report_builder.log_score_changes — sweep over stored records (stub scorer)
"""
import sqlite3

import history_logic as hl
from analysis.report_builder import log_score_changes, score_key
from data.store import DataStore


def _store(tmp_path):
    return DataStore(properties_path=str(tmp_path / "scores.db"))


A = ("1 Main St", "2025-01-01")
B = ("2 King St", "2025-02-01")


# ── pure comparison ───────────────────────────────────────────────────────────

def test_normalize_score_rounds_to_display_precision():
    assert hl.normalize_score(71.04) == 71.0
    assert hl.normalize_score("64.26") == 64.3
    assert hl.normalize_score(None) is None
    assert hl.normalize_score(float("nan")) is None


def test_diff_scores_reports_only_real_moves():
    prev = {A: 70.0, B: 55.0}
    cur = {A: 70.02, B: 58.5}           # A within rounding, B moved
    assert hl.diff_scores(prev, cur) == [(B, 55.0, 58.5)]


def test_diff_scores_first_sighting_is_not_a_change():
    assert hl.diff_scores({}, {A: 70.0}) == []


def test_diff_scores_to_and_from_unscored():
    assert hl.diff_scores({A: 70.0, B: None}, {A: None, B: 40.0}) == [
        (A, 70.0, None), (B, None, 40.0)]


# ── DataStore ─────────────────────────────────────────────────────────────────

def test_first_sweep_is_baseline_only(tmp_path):
    s = _store(tmp_path)
    assert s.record_scores({A: 70.0, B: None}) == []
    assert s.load_score_log() == []


def test_changed_score_is_logged_once(tmp_path):
    s = _store(tmp_path)
    s.record_scores({A: 70.0, B: 55.0})
    changes = s.record_scores({A: 72.4, B: 55.0})
    assert [(c["address"], c["old_score"], c["new_score"]) for c in changes] == [
        ("1 Main St", 70.0, 72.4)]
    # Same scores again: nothing new.
    assert s.record_scores({A: 72.4, B: 55.0}) == []
    log = s.load_score_log()
    assert len(log) == 1
    assert log[0]["listing_date"] == "2025-01-01" and log[0]["logged_at"]


def test_successive_changes_chain(tmp_path):
    s = _store(tmp_path)
    s.record_scores({A: 70.0})
    s.record_scores({A: 65.0})
    s.record_scores({A: None})
    s.record_scores({A: 80.0})
    assert [(r["old_score"], r["new_score"]) for r in s.load_score_log()] == [
        (70.0, 65.0), (65.0, None), (None, 80.0)]


def test_partial_sweep_leaves_other_properties_alone(tmp_path):
    s = _store(tmp_path)
    s.record_scores({A: 70.0, B: 55.0})
    s.record_scores({A: 71.0})          # B not in this sweep
    assert s.record_scores({A: 71.0, B: 55.0}) == []   # B still compared to 55.0
    assert len(s.load_score_log()) == 1


def test_load_score_log_filters_by_property(tmp_path):
    s = _store(tmp_path)
    s.record_scores({A: 70.0, B: 55.0})
    s.record_scores({A: 71.0, B: 50.0})
    assert [r["address"] for r in s.load_score_log(address="2 King St")] == ["2 King St"]
    assert s.load_score_log(address="2 King St", listing_date="1999-01-01") == []


def test_upgrade_from_v6_creates_tables(tmp_path):
    path = tmp_path / "old.db"
    DataStore(properties_path=str(path)).load_properties()
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE score_log"); conn.execute("DROP TABLE property_scores")
    conn.execute("PRAGMA user_version = 6"); conn.commit(); conn.close()
    s = DataStore(properties_path=str(path))
    s.record_scores({A: 70.0})
    assert s.record_scores({A: 60.0})[0]["new_score"] == 60.0
    conn = sqlite3.connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == DataStore.SCHEMA_VERSION >= 7
    conn.close()


# ── sweep over stored records ─────────────────────────────────────────────────

class _FakeScorer:
    """Stands in for PropertyScorer: score is read straight off the record."""
    def score_property(self, p):
        return {"score": p.get("_score")}


def test_log_score_changes_sweeps_stored_properties(tmp_path):
    s = _store(tmp_path)
    s.save_property({"address": "1 Main St", "listing_date": "2025-01-01", "_score": 70.0})
    s.save_property({"address": "2 King St", "listing_date": "2025-02-01", "_score": None})
    assert log_score_changes(s, _FakeScorer()) == []          # baseline
    s.update_property(0, {"_score": 61.3})
    s.update_property(1, {"_score": 45.0})
    changes = log_score_changes(s, _FakeScorer())
    assert {(c["address"], c["old_score"], c["new_score"]) for c in changes} == {
        ("1 Main St", 70.0, 61.3), ("2 King St", None, 45.0)}


def test_score_key_uses_unique_identity():
    assert score_key({"address": "1 Main St", "listing_date": "2025-01-01"}) == A
    assert score_key({"address": None}) == ("", "")
