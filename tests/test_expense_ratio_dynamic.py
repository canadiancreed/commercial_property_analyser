"""
v5.11.0 — expense ratios are dynamic.

The ratio a listing is analysed at is resolved from the `expense_ratios` config
document every time it is analysed. Nothing is frozen on the record (the record's
`expense_ratio` is a deliberate per-listing override or None), and no percentage is
written in the Python outside data/seeds.

Covers: the resolver's rules, a Settings change reaching existing records, a type /
lease change picking up the new ratio, overrides surviving re-analysis, the schema-v8
migration that clears the previously frozen values, and a guard against the hardcoded
tables coming back.
"""
import json
import os
import re
import sqlite3
from unittest.mock import MagicMock

import pytest

from analysis import expense_ratio_config as erc
from analysis.analyzer import CommercialPropertyAnalyzer, build_partial_record
from analysis.rent_resolver import RentResolver
from analysis.report_builder import (
    record_to_prop, reanalyze_properties, build_report_row, run_pending_reanalysis)
from data import seeds
from data.store import DataStore
from reporting.vacancy_report import vacancy_grid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def store(tmp_path):
    """A real SQLite store with the expense-ratio loader routed through it."""
    s = DataStore(properties_path=str(tmp_path / "t.db"))
    erc.set_store(s)
    yield s
    erc.set_store(None)


@pytest.fixture(autouse=True)
def _reset_loader():
    yield
    erc.set_store(None)


def _resolver(comm_rate=20.0):
    comm = MagicMock(); comm.get_rent_per_sqft.return_value = comm_rate
    res = MagicMock(); res.get_rates.return_value = None
    return RentResolver(comm, res, MagicMock())


def _record(**overrides):
    rec = {
        "address": "1 Main St", "mls_number": "", "status": "active",
        "listing_date": "2026-01-01", "created_at": "2026-01-01",
        "last_modified": "2026-01-01", "analyzed_on": "2026-01-01",
        "asking_price": 900_000, "original_price": 900_000,
        "total_sq_ft": 4_000, "property_taxes": 8_000,
        "down_payment_pct": 0.25, "interest_rate": 0.055, "term_years": 25, "hold_years": 10,
        "lease_type": "Normal", "construction_cost": 0,
        "city": "Ottawa", "province": "ON", "property_type": "Office",
        "annual_rent": None, "commercial_rent": 80_000.0, "residential_rent": 0.0,
        "commercial_rent_user_entered": True, "residential_rent_user_entered": False,
        "rent_breakdown": [], "vacancy_rate": 0.05, "noi_growth_rate": None,
        "unit_mix": {"bachelor": 0, "one_br": 0, "two_br": 0, "three_br": 0,
                     "four_br": 0, "unknown": 0, "floors": 1},
        "floors": 1, "hotel_rooms": 0, "hotel_adr": None, "hotel_occupancy": None,
        "results": [],
    }
    rec.update(overrides)
    return rec


def _analyze(record):
    return CommercialPropertyAnalyzer(record_to_prop(record), _resolver()).to_record(existing=record)


def _metric(record, name):
    return next(r["value"] for r in record["results"] if r["metric"] == name)


def _noi(record):
    return float(_metric(record, "NOI").replace("$", "").replace(",", ""))


def _set_type_ratio(ptype, value):
    cfg = json.loads(json.dumps(erc.load_expense_ratio_config()))
    cfg["by_type"][ptype] = value
    erc.save_expense_ratio_config(cfg)


# ── The shipped document and the resolver's rules ─────────────────────────────

class TestResolver:
    def test_seed_document_is_valid(self):
        erc.validate(seeds.CONFIG_DEFAULTS["expense_ratios"])

    def test_every_listing_type_has_a_ratio_and_a_range(self):
        cfg = erc.load_expense_ratio_config()
        for key in ("office", "retail", "industrial", "retail-office",
                    "multi-family", "residential", "hotel"):
            assert 0 < cfg["by_type"][key] < 1
            lo, hi = cfg["ranges"][key]
            assert lo <= cfg["by_type"][key] <= hi

    def test_type_ratio(self):
        r = erc.resolve("Multi-Family", "Normal")
        assert (r.rate, r.source, r.key) == (
            erc.load_expense_ratio_config()["by_type"]["multi-family"], "type", "multi-family")

    def test_type_lookup_ignores_case_and_spaces(self):
        assert erc.resolve("  hOTEL ").rate == erc.resolve("Hotel").rate

    def test_nnn_replaces_the_type_ratio_on_commercial(self):
        r = erc.resolve("Retail", "NNN", own_rent=True)
        assert (r.rate, r.source) == (erc.load_expense_ratio_config()["nnn"], "nnn")

    @pytest.mark.parametrize("ptype", ["Multi-Family", "Residential"])
    def test_nnn_never_applies_to_residential_types(self, ptype):
        assert erc.resolve(ptype, "NNN").rate == erc.resolve(ptype, "Normal").rate
        assert erc.resolve(ptype, "NNN").source == "type"

    def test_untyped_and_unknown_types(self):
        cfg = erc.load_expense_ratio_config()
        assert erc.resolve(None).rate == cfg["untyped"]
        assert erc.resolve("Warehouse").source == "untyped"

    def test_override_wins_and_is_labelled(self):
        r = erc.resolve("Hotel", "NNN", override=0.5)
        assert (r.rate, r.source, r.label) == (0.5, "override", "override")

    def test_zero_override_is_an_override(self):
        assert erc.resolve("Office", override=0.0).rate == 0.0

    def test_range_follows_the_same_rules(self):
        cfg = erc.load_expense_ratio_config()
        assert erc.range_for("Office", "NNN", own_rent=True) == tuple(cfg["ranges"]["nnn"])
        assert erc.range_for("Multi-Family", "NNN") == tuple(cfg["ranges"]["multi-family"])
        assert erc.range_for(None) is None

    @pytest.mark.parametrize("bad", [
        {},                                                         # missing keys
        {"by_type": {}, "nnn": 0.08, "untyped": 0.4, "ranges": {}},  # no types
        {"by_type": {"office": 42}, "nnn": 0.08, "untyped": 0.4, "ranges": {}},   # a percent, not a fraction
        {"by_type": {"office": 0.4}, "nnn": "x", "untyped": 0.4, "ranges": {}},
        {"by_type": {"office": 0.4}, "nnn": 0.08, "untyped": 0.4, "ranges": {"office": [0.5, 0.3]}},
    ])
    def test_invalid_documents_are_rejected(self, bad):
        with pytest.raises(erc.ExpenseRatioConfigError):
            erc.validate(bad)

    def test_save_rejects_without_writing(self, store):
        before = erc.load_expense_ratio_config()["by_type"]["office"]
        with pytest.raises(erc.ExpenseRatioConfigError):
            erc.save_expense_ratio_config({"by_type": {"office": 5}, "nnn": 0.08,
                                           "untyped": 0.4, "ranges": {}})
        assert erc.load_expense_ratio_config(force_reload=True)["by_type"]["office"] == before


# ── Nothing is frozen on the record ───────────────────────────────────────────

class TestRecordIsNotFrozen:
    def test_analysis_does_not_write_the_ratio_back_as_an_input(self, store):
        rec = _analyze(_record())
        assert rec["expense_ratio"] is None
        assert rec["expense_ratio_applied"] == erc.load_expense_ratio_config()["by_type"]["office"]
        assert rec["expense_ratio_source"] == "type default"

    def test_partial_record_carries_no_ratio(self):
        from models.property_input import PropertyInput
        prop = PropertyInput(original_price=1, asking_price=1, total_sq_ft=1, property_taxes=0,
                             down_payment_pct=0.2, interest_rate=0.05, term_years=25,
                             property_type="Hotel")
        rec = build_partial_record(prop)
        assert rec["expense_ratio"] is None and rec["expense_ratio_applied"] is None

    def test_settings_change_reaches_an_existing_record(self, store):
        store.save_property(_analyze(_record()))
        before = store.load_properties()[0]
        _set_type_ratio("office", 0.50)
        reanalyze_properties(store, _resolver(), CommercialPropertyAnalyzer)
        after = store.load_properties()[0]
        assert after["expense_ratio"] is None
        assert after["expense_ratio_applied"] == 0.50
        # EGI = 80,000 x (1 - 0.05) = 76,000; NOI = EGI x (1 - ratio)
        assert _noi(before) == pytest.approx(76_000 * (1 - 0.46), abs=0.01)
        assert _noi(after) == pytest.approx(76_000 * 0.50, abs=0.01)

    def test_changing_it_back_restores_the_record(self, store):
        store.save_property(_analyze(_record()))
        original = _noi(store.load_properties()[0])
        _set_type_ratio("office", 0.50)
        reanalyze_properties(store, _resolver(), CommercialPropertyAnalyzer)
        _set_type_ratio("office", 0.46)
        reanalyze_properties(store, _resolver(), CommercialPropertyAnalyzer)
        assert _noi(store.load_properties()[0]) == pytest.approx(original, abs=0.01)

    def test_repeated_reanalysis_never_freezes(self, store):
        store.save_property(_analyze(_record()))
        for _ in range(3):
            reanalyze_properties(store, _resolver(), CommercialPropertyAnalyzer)
        assert store.load_properties()[0]["expense_ratio"] is None

    def test_type_change_picks_up_the_new_ratio(self, store):
        cfg = erc.load_expense_ratio_config()
        rec = _analyze(_record(property_type="Office"))
        assert rec["expense_ratio_applied"] == cfg["by_type"]["office"]
        rec["property_type"] = "Retail"
        assert _analyze(rec)["expense_ratio_applied"] == cfg["by_type"]["retail"]

    def test_lease_change_picks_up_the_nnn_ratio(self, store):
        rec = _analyze(_record(property_type="Retail"))
        rec["lease_type"] = "NNN"
        again = _analyze(rec)
        assert again["expense_ratio_applied"] == erc.load_expense_ratio_config()["nnn"]
        assert again["expense_ratio_source"] == "NNN lease"

    def test_override_survives_reanalysis_and_a_settings_change(self, store):
        store.save_property(_analyze(_record(expense_ratio=0.55)))
        _set_type_ratio("office", 0.30)
        reanalyze_properties(store, _resolver(), CommercialPropertyAnalyzer)
        rec = store.load_properties()[0]
        assert rec["expense_ratio"] == 0.55
        assert rec["expense_ratio_applied"] == 0.55
        assert rec["expense_ratio_source"] == "override"
        assert _metric(rec, "Expense Ratio") == "55.0% (override)"

    def test_clearing_the_override_returns_to_settings(self, store):
        rec = _analyze(_record(expense_ratio=0.55))
        rec["expense_ratio"] = None
        assert _analyze(rec)["expense_ratio_applied"] == \
            erc.load_expense_ratio_config()["by_type"]["office"]

    def test_report_row_shows_the_plain_ratio_without_an_override(self, store):
        assert _metric(_analyze(_record()), "Expense Ratio") == "46.0%"

    def test_mixed_use_records_its_blended_ratio(self, store):
        rec = _analyze(_record(property_type="Mixed-Use", commercial_rent=40_000.0,
                               residential_rent=60_000.0, residential_rent_user_entered=True))
        assert rec["expense_ratio"] is None
        assert rec["expense_ratio_source"] == "mixed-use components (blended)"
        assert 0 < rec["expense_ratio_applied"] < 1

    def test_mixed_use_residential_part_follows_the_residential_ratio(self, store):
        base = _record(property_type="Mixed-Use", commercial_rent=40_000.0,
                       residential_rent=60_000.0, residential_rent_user_entered=True)
        before = _noi(_analyze(base))
        _set_type_ratio("residential", 0.60)
        assert _noi(_analyze(base)) < before


# ── The listing form (desktop app save path) ──────────────────────────────────

class TestFormRoundTrip:
    FIN = {"down_payment_pct": 0.2, "interest_rate": 0.05, "term_years": 25, "hold_years": 10}

    def test_edit_form_prefills_blank_for_a_listing_that_follows_settings(self, store):
        import form_logic as fl
        rec = _analyze(_record())
        assert fl.prefill_pct("expense_ratio", {}, rec) is None

    def test_saving_with_the_field_blank_does_not_freeze_the_ratio(self, store):
        import form_logic as fl
        prop = fl.build_property_input(
            {"address": "a", "asking_price": 500_000, "property_type": "Hotel"}, self.FIN)
        assert prop.expense_ratio is None
        assert prop.expense_ratio_applied == erc.load_expense_ratio_config()["by_type"]["hotel"]

    def test_a_typed_value_is_kept_as_an_override_and_prefills_on_edit(self, store):
        import form_logic as fl
        prop = fl.build_property_input(
            {"address": "a", "asking_price": 500_000, "property_type": "Office",
             "commercial_rent": 80_000, "total_sq_ft": 4_000, "expense_ratio": 50}, self.FIN)
        rec = CommercialPropertyAnalyzer(prop, _resolver()).to_record()
        assert rec["expense_ratio"] == 0.5 and rec["expense_ratio_source"] == "override"
        assert fl.prefill_pct("expense_ratio", {}, rec) == 50.0


# ── Reports read the applied ratio ────────────────────────────────────────────

class TestReports:
    def test_report_row_uses_applied_ratio(self, store):
        row = build_report_row(_analyze(_record()), {}, {})
        assert row["expense_ratio"] == erc.load_expense_ratio_config()["by_type"]["office"]
        assert row["expense_ratio_source"] == "type default"

    def test_report_row_for_a_record_never_reanalysed_resolves_from_settings(self):
        """A pre-v5.11.0 record has no `expense_ratio_applied` yet."""
        row = build_report_row(_record(property_type="Hotel", expense_ratio=None), {}, {})
        assert row["expense_ratio"] == erc.load_expense_ratio_config()["by_type"]["hotel"]

    def test_vacancy_grid_falls_back_to_the_type_ratio(self):
        base = {"comm_rent": 100_000, "res_rent": 0, "asking": 1_000_000, "type": "Hotel",
                "down_pct": 0.25, "rate": 0.055, "term": 25, "hold": 5}
        hotel = erc.load_expense_ratio_config()["by_type"]["hotel"]
        occ, cap, _cf = vacancy_grid(base)[0]
        assert cap == pytest.approx(100_000 * occ * (1 - hotel) / 1_000_000 * 100)

    def test_vacancy_grid_honours_a_zero_ratio(self):
        row = {"comm_rent": 100_000, "res_rent": 0, "asking": 1_000_000, "type": "Hotel",
               "expense_ratio": 0.0}
        assert vacancy_grid(row)[0][1] == pytest.approx(10.0)


# ── Schema v8: clear what earlier versions froze ──────────────────────────────

class TestMigrationV8:
    @staticmethod
    def _downgrade(path, version=7):
        conn = sqlite3.connect(path)
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit(); conn.close()

    def _legacy_db(self, tmp_path, records):
        path = str(tmp_path / "old.db")
        s = DataStore(properties_path=path)
        for r in records:
            s.save_property(r)
        self._downgrade(path)
        return path

    def test_clears_every_stored_ratio(self, tmp_path):
        path = self._legacy_db(tmp_path, [
            _record(address="A", property_type="Hotel", expense_ratio=0.40),
            _record(address="B", property_type="Multi-Family", expense_ratio=0.45),
            _record(address="C", property_type="Office", expense_ratio=None),
        ])
        props = DataStore(properties_path=path).load_properties()
        assert [p["expense_ratio"] for p in props] == [None, None, None]
        assert [p["address"] for p in props] == ["A", "B", "C"]

    def test_leaves_every_other_field_alone(self, tmp_path):
        original = _record(address="A", expense_ratio=0.40, notes="keep me", vacancy_rate=0.07)
        path = self._legacy_db(tmp_path, [original])
        after = DataStore(properties_path=path).load_properties()[0]
        assert {k: v for k, v in after.items() if k != "expense_ratio"} == \
               {k: v for k, v in original.items() if k != "expense_ratio"}

    def test_flags_a_one_time_reanalysis(self, tmp_path):
        path = self._legacy_db(tmp_path, [_record(expense_ratio=0.40)])
        s = DataStore(properties_path=path)
        assert "1 stored value(s) cleared" in s.reanalysis_pending()

    def test_no_flag_when_nothing_was_stored(self, tmp_path):
        path = self._legacy_db(tmp_path, [_record(expense_ratio=None)])
        assert "expense" not in DataStore(properties_path=path).reanalysis_pending()   # v12 asks

    def test_new_database_owes_nothing(self, tmp_path):
        s = DataStore(properties_path=str(tmp_path / "new.db"))
        assert s.load_properties() == [] and s.reanalysis_pending() is None

    def test_stamps_the_schema_version_and_runs_once(self, tmp_path):
        path = self._legacy_db(tmp_path, [_record(expense_ratio=0.40)])
        s = DataStore(properties_path=path)
        s.load_properties()
        conn = sqlite3.connect(path)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == DataStore.SCHEMA_VERSION >= 8
        conn.close()
        # An override entered after the upgrade must never be cleared by a later start.
        rec = s.load_properties()[0]; rec["expense_ratio"] = 0.55
        s.save_property(rec)
        assert DataStore(properties_path=path).load_properties()[0]["expense_ratio"] == 0.55

    def test_pending_reanalysis_moves_legacy_records_to_the_type_ratio(self, tmp_path):
        path = self._legacy_db(tmp_path, [
            _record(address="H", property_type="Office", expense_ratio=0.40)])
        s = DataStore(properties_path=path)
        erc.set_store(s)
        res = run_pending_reanalysis(s, _resolver(), CommercialPropertyAnalyzer)
        assert res["updated"] == 1 and "cleared" in res["reason"]
        rec = s.load_properties()[0]
        assert rec["expense_ratio_applied"] == erc.load_expense_ratio_config()["by_type"]["office"]
        assert s.reanalysis_pending() is None
        assert run_pending_reanalysis(s, _resolver(), CommercialPropertyAnalyzer) is None

    def test_existing_database_receives_the_new_document(self, tmp_path):
        """The document did not exist before v5.11.0; a database seeded earlier must
        still get it (first read seeds it) — the v5.7.2 lesson."""
        path = str(tmp_path / "seeded.db")
        s = DataStore(properties_path=path, seed=True)
        s.ensure_seeded()
        conn = sqlite3.connect(path)
        conn.execute("DELETE FROM config WHERE name = 'expense_ratios'")
        conn.commit(); conn.close()
        s2 = DataStore(properties_path=path, seed=True)
        assert s2.read_config("expense_ratios")["by_type"]["hotel"] == \
            seeds.CONFIG_DEFAULTS["expense_ratios"]["by_type"]["hotel"]
        conn = sqlite3.connect(path)
        assert conn.execute(
            "SELECT COUNT(*) FROM config WHERE name = 'expense_ratios'").fetchone()[0] == 1
        conn.close()


# ── No hardcoded ratios ───────────────────────────────────────────────────────

class TestNoHardcoding:
    _BANNED = re.compile(r"EXPENSE_RATIO_DEFAULTS|EXPENSE_RATIO_RANGES|_DEF_EXPENSE_RATIO")
    _SKIP_DIRS = {".env", ".git", ".claude", "build", "dist", "tests", "__pycache__", "node_modules"}

    def test_the_hardcoded_tables_are_gone(self):
        offenders = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in self._SKIP_DIRS]
            for name in filenames:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(dirpath, name)
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    if self._BANNED.search(fh.read()):
                        offenders.append(os.path.relpath(path, ROOT))
        assert offenders == []

    def test_the_model_does_not_default_the_ratio(self):
        with open(os.path.join(ROOT, "models", "property_input.py"), encoding="utf-8") as fh:
            src = fh.read()
        assert "self.expense_ratio =" not in src
