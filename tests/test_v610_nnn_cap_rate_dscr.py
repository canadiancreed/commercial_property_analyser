"""
v6.1.0 — NNN ratio only on a listing's own (net) rent, Cap Rate scored per property type,
the two-level DSCR warning, overrides on Mixed-Use, direct total rent surviving
re-analysis, and the schema-v10 settings upgrade.
"""
import glob
import json
import sqlite3
from unittest.mock import MagicMock

import pytest

from analysis import dscr_warning, expense_ratio_config as erc, screener_config
from analysis.analyzer import CommercialPropertyAnalyzer
from analysis.rent_resolver import RentResolver
from analysis.report_builder import build_report_row, record_to_prop, reanalyze_properties
from data import seeds
from data.store import DataStore
from reporting.printer import ReportPrinter
from reporting.property_report import PropertyReportGenerator
from scoring.scorer import CAP_RATE_BY_TYPE, PropertyScorer, cap_rate_ramp
from ui.config_editor import ConfigEditorMixin
import form_logic

SQFT = 1_000


@pytest.fixture(autouse=True)
def _seed_config():
    erc.set_store(None); screener_config.set_store(None)
    yield
    erc.set_store(None); screener_config.set_store(None)


def _resolver(comm=32.0, res=None):
    c = MagicMock(); c.get_rent_per_sqft.return_value = comm; c.get_rate_source.return_value = "Src"
    r = MagicMock(); r.get_rates.return_value = res
    return RentResolver(c, r, MagicMock())


def _record(**kw):
    rec = {
        "address": "1 Main St", "status": "active", "listing_date": "2026-01-01",
        "asking_price": 200_000, "original_price": 200_000, "total_sq_ft": SQFT,
        "property_taxes": 0, "city": "Ottawa", "province": "ON", "property_type": "Office",
        "lease_type": "Normal", "vacancy_rate": 0.0, "unit_mix": {"floors": 1}, "results": [],
    }
    rec.update(kw)
    return rec


def _own(rent_per_sqft, **kw):
    return _record(commercial_rent=rent_per_sqft * SQFT, commercial_rent_user_entered=True, **kw)


def _run(rec, **resolver_kw):
    return CommercialPropertyAnalyzer(record_to_prop(rec), _resolver(**resolver_kw))


def _noi_psf(rec):
    return _run(rec).income.est_noi / SQFT


# ── NOI and the NNN rule ──────────────────────────────────────────────────────

class TestNnnRule:
    def test_office_on_city_average(self):
        assert _noi_psf(_record()) == pytest.approx(17.28)

    def test_nnn_office_on_city_average_ignores_the_tag(self):
        a = _run(_record(lease_type="NNN"))
        assert a.income.est_noi / SQFT == pytest.approx(17.28)
        assert a.prop.expense_ratio_source == "type default"

    def test_nnn_office_with_its_own_rent(self):
        assert _noi_psf(_own(20, lease_type="NNN")) == pytest.approx(18.40)

    def test_own_rent_without_the_tag_uses_the_type_ratio(self):
        assert _noi_psf(_own(20)) == pytest.approx(20 * 0.54)

    def test_reanalysis_does_not_turn_a_city_average_into_an_own_rent(self):
        first = _run(_record(lease_type="NNN")).to_record()
        assert first["commercial_rent"] == 32_000        # stored, but still a market figure
        assert _noi_psf(first) == pytest.approx(17.28)

    @pytest.mark.parametrize("ptype", ["Multi-Family", "Residential"])
    def test_never_residential(self, ptype):
        assert erc.resolve(ptype, "NNN", own_rent=True).source == "type"

    def test_override_wins(self):
        for lease in ("Normal", "NNN"):
            a = _run(_own(20, lease_type=lease, expense_ratio=0.73))
            assert a.income.oer_ratio == pytest.approx(73)

    def test_record_and_property_agree_on_own_rent(self):
        for rec in (_record(), _own(20), _record(annual_rent=9_000, annual_rent_user_entered=True),
                    _record(property_type="Mixed-Use", annual_rent=9_000,
                            annual_rent_user_entered=True)):
            assert erc.record_has_own_rent(rec) == record_to_prop(rec).has_own_commercial_rent


class TestMixedUse:
    RES = {"one_br": 1_000}

    def _mixed(self, **kw):
        kw.setdefault("unit_mix", {"one_br": 2, "floors": 2})
        return _record(property_type="Mixed-Use", **kw)

    def test_tag_ignored_on_city_average(self):
        m = _run(self._mixed(lease_type="NNN"), res=self.RES).mixed_use
        assert (m.comm_ratio, m.res_ratio) == (0.40, 0.40)

    def test_nnn_on_the_commercial_part_only_with_own_rent(self):
        m = _run(self._mixed(lease_type="NNN", commercial_rent=20_000,
                             commercial_rent_user_entered=True), res=self.RES).mixed_use
        assert (m.comm_ratio, m.res_ratio) == (0.08, 0.40)

    def test_own_residential_rent_alone_does_not_trigger_nnn(self):
        m = _run(self._mixed(lease_type="NNN", residential_rent=24_000,
                             residential_rent_user_entered=True), res=self.RES).mixed_use
        assert m.comm_ratio == 0.40

    def test_direct_total_cannot_be_split_so_stays_gross(self):
        m = _run(self._mixed(lease_type="NNN", annual_rent=50_000,
                             annual_rent_user_entered=True), res=self.RES).mixed_use
        assert m.comm_ratio == 0.40

    def test_override_applies_to_the_whole_building(self):
        a = _run(self._mixed(expense_ratio=0.73), res=self.RES)
        rec = a.to_record()
        assert a.income.oer_ratio == pytest.approx(73)
        assert (rec["expense_ratio_applied"], rec["expense_ratio_source"]) == (0.73, "override")
        assert any(r["value"] == "73.00% (override)" for r in rec["results"])


class TestDirectTotalRent:
    def _entered(self, **kw):
        return _record(annual_rent=20_000, annual_rent_user_entered=True, **kw)

    def test_survives_repeated_reanalysis(self, tmp_path):
        store = DataStore(properties_path=str(tmp_path / "t.db"))
        store.save_property(_run(self._entered()).to_record())
        for _ in range(2):
            reanalyze_properties(store, _resolver(), CommercialPropertyAnalyzer)
        rec = store.load_properties()[0]
        assert rec["annual_rent"] == 20_000 and rec["annual_rent_user_entered"] is True

    def test_counts_as_the_listings_own_net_rent(self):
        assert _noi_psf(self._entered(lease_type="NNN")) == pytest.approx(18.40)

    def test_form_sets_the_flag_and_prefills_it_back(self):
        fin = {"down_payment_pct": .25, "interest_rate": .05, "term_years": 25, "hold_years": 25}
        assert form_logic.build_property_input({"annual_rent": 20_000}, fin).annual_rent_user_entered
        assert not form_logic.build_property_input({}, fin).annual_rent_user_entered
        stored = _run(self._entered()).to_record()
        assert form_logic.rent_prefills({}, stored)["annual_rent"] == 20_000
        market = _run(_record()).to_record()
        assert form_logic.rent_prefills({}, market)["annual_rent"] is None


@pytest.mark.parametrize("ptype", ["Office", "Retail", "Industrial", "Retail-Office", "Hotel"])
def test_the_shipped_ratio_of_a_type_is_never_graded_poor(ptype):
    kw = dict(hotel_rooms=10, hotel_adr=100, hotel_occupancy=0.5) if ptype == "Hotel" else {}
    assert _run(_record(property_type=ptype, **kw)).income._oer_grade() == "GOOD"


# ── Cap Rate per property type ────────────────────────────────────────────────

def _scored(cap, ptype, raw_dscr=1.5):
    rec = _record(property_type=ptype, financing_robustness=50.0, results=[
        {"metric": "Cap Rate", "value": f"{cap}%", "grade": ""},
        {"metric": "DSCR", "value": "1.50", "grade": ""}], dscr=raw_dscr)
    return PropertyScorer(MagicMock(
        read_config=lambda n: json.loads(json.dumps(seeds.CONFIG_DEFAULTS[n])),
        load_city_distances=lambda: {}, load_city_demographics=lambda: {})).score_property(rec)


class TestCapRateByType:
    # The breakdown is 0-100, i.e. ten times the 0-10 component score.
    @pytest.mark.parametrize("ptype,cap,score", [
        ("Office", 8.3, 4.0), ("Multi-Family", 4.8, 4.0),
        ("Industrial", 8.0, 10.0), ("Industrial", 4.5, 0.0),
        (None, 5.6, 0.0), (None, 8.1, 10.0), ("Mixed-Use", 7.0, 10.0),
    ])
    def test_component_score(self, ptype, cap, score):
        assert _scored(cap, ptype)["breakdown"]["Cap Rate"] / 10 == pytest.approx(score)

    def test_every_type_has_its_own_pair(self):
        assert seeds.CONFIG_DEFAULTS["score_weights"][CAP_RATE_BY_TYPE] == {
            "multi-family": [3.8, 6.3], "residential": [3.8, 6.3], "mixed-use": [4.5, 7.0],
            "industrial": [5.0, 7.5], "retail": [5.3, 7.8], "untyped": [5.6, 8.1],
            "retail-office": [6.3, 8.8], "office": [7.3, 9.8], "hotel": [7.5, 10.0]}

    def test_lookup_fallbacks(self):
        assert cap_rate_ramp({}, "Mixed_Use") == [4.5, 7.0]
        assert cap_rate_ramp({CAP_RATE_BY_TYPE: {"untyped": [1, 2]}}, "Office") == [1, 2]

    def test_report_carries_the_ramp_the_listing_was_scored_on(self):
        s = _scored(8.3, "Office")
        assert build_report_row(_record(), s, {})["ramps"]["cap_rate"] == [7.3, 9.8]

    def test_terminal_editor(self, monkeypatch, capsys):
        answers = iter(["4 6.5", "9 1", "x"])
        monkeypatch.setattr("builtins.input", lambda *_: next(answers, ""))
        cfg = {}
        ConfigEditorMixin._edit_cap_rate_types(cfg)
        shipped = seeds.CONFIG_DEFAULTS["score_weights"][CAP_RATE_BY_TYPE]
        assert cfg[CAP_RATE_BY_TYPE] == {**shipped, "multi-family": [4.0, 6.5]}
        assert capsys.readouterr().out.count("Invalid") == 2


def test_weights_total_100_and_dscr_is_not_counted_twice():
    w = seeds.CONFIG_DEFAULTS["score_weights"]["weights"]
    assert sum(w.values()) == pytest.approx(1.0)
    assert (w["DSCR"], w["Financing Robustness"]) == (0.0, 0.30)


def test_robustness_uses_its_floor_and_ceiling():
    assert _scored(5, "Office")["breakdown"]["Financing Robustness"] == pytest.approx(50.0)


# ── DSCR warning ──────────────────────────────────────────────────────────────

class TestDscrWarning:
    @pytest.mark.parametrize("dscr,level", [
        (0.99, "uncovered"), (1.00, "thin"), (1.19, "thin"), (1.1973, "thin"),
        (1.20, None), (1.2 - 1e-12, None), (2.0, None)])
    def test_levels(self, dscr, level):
        w = dscr_warning.assess({"dscr": dscr})
        assert (w and w["level"]) == level

    def test_wording(self):
        assert dscr_warning.assess({"dscr": 1.19})["text"].startswith("DSCR below 1.20")
        assert dscr_warning.assess({"dscr": 0.5})["text"].startswith("DSCR below 1.00")

    @pytest.mark.parametrize("rec", [
        {}, {"dscr": None}, {"dscr": float("inf")},
        {"results": [{"metric": "DSCR", "value": "N/A (no debt)"}]}])
    def test_silent_when_it_cannot_be_calculated(self, rec):
        assert dscr_warning.assess(rec) is None

    def test_older_record_falls_back_to_the_displayed_value(self):
        rec = {"results": [{"metric": "DSCR", "value": "1.19"}]}
        assert dscr_warning.assess(rec)["level"] == "thin"

    def test_no_debt_analysis_stores_no_dscr(self):
        prop = record_to_prop(_record()); prop.down_payment_pct = 1.0
        rec = CommercialPropertyAnalyzer(prop, _resolver()).to_record()
        assert rec["dscr"] is None and dscr_warning.assess(rec) is None

    def test_never_changes_the_score(self):
        rec = _record(financing_robustness=50.0, results=[
            {"metric": "Cap Rate", "value": "8.0%", "grade": ""},
            {"metric": "DSCR", "value": "1.50", "grade": ""}])
        scorer = PropertyScorer(MagicMock(
            read_config=lambda n: seeds.CONFIG_DEFAULTS[n],
            load_city_distances=lambda: {}, load_city_demographics=lambda: {}))
        shown  = scorer.score_property({**rec, "dscr": 1.5})
        warned = scorer.score_property({**rec, "dscr": 1.1})
        assert warned["dscr_warning"] and not shown["dscr_warning"]
        assert warned["score"] == shown["score"]

    def test_quoted_price_really_reaches_the_line(self):
        for build in (0, 40_000):
            rec = _run(_record(asking_price=300_000, construction_cost=build)).to_record()
            w = dscr_warning.assess(rec)
            assert w and w["price"] < 300_000
            at = _run(_record(asking_price=w["price"], construction_cost=build)).debt.dscr
            above = _run(_record(asking_price=w["price"] + 1_000, construction_cost=build)).debt.dscr
            assert at >= 1.20 > above

    def test_no_price_when_construction_alone_is_too_much(self):
        w = dscr_warning.assess({"dscr": 0.2, "asking_price": 10_000, "construction_cost": 500_000})
        assert w["price"] is None

    def test_shown_on_the_report_card_only(self, capsys):
        rec = {**_run(_record(asking_price=300_000)).to_record(), "address": "9 Thin St"}
        scored = _scored(5, "Office", raw_dscr=rec["dscr"])
        html = PropertyReportGenerator().render([build_report_row(rec, scored, {})])
        assert html.count("${coverHtml(p)}") == 1                # the card only, not the popup
        assert scored["dscr_warning"]["text"].split(" — ")[0] in html
        ReportPrinter.list_properties(MagicMock(load_properties=lambda: [rec]))
        assert "DSCR below" not in capsys.readouterr().out       # not in the property list


# ── Schema v10 ────────────────────────────────────────────────────────────────

class TestMigrationV10:
    def _old_db(self, tmp_path, records=()):
        path = str(tmp_path / "properties.db")
        s = DataStore(properties_path=path)
        for r in records:
            s.save_property(r)
        old = {n: json.loads(json.dumps(seeds.CONFIG_DEFAULTS[n]))
               for n in ("score_weights", "expense_ratios", "screener")}
        sw = old["score_weights"]
        sw.pop("cap_rate_thresholds")
        sw["weights"].update({"DSCR": 0.2, "Financing Robustness": 0.1})
        sw["thresholds"].update({"Cap Rate": [3.0, 9.0], "DOM": [0.0, 200.0]})
        sw["city_score_weights"]["act_cap"] = 0.5
        old["expense_ratios"]["by_type"].update({"office": 0.42, "warehouse": 0.2})
        old["expense_ratios"]["ranges"]["office"] = [0.1, 0.9]
        old["screener"]["mixed_use_commercial_gross_expense_ratio"] = 0.5
        for k in ("dscr_warning_uncovered", "dscr_warning_thin"):
            old["screener"].pop(k)
        for name, doc in old.items():
            s.write_config(name, doc)
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA user_version = 9"); conn.commit(); conn.close()
        return path, old

    def test_settings_set_and_the_rest_left_alone(self, tmp_path):
        path, _ = self._old_db(tmp_path)
        s = DataStore(properties_path=path)
        sw, er, sc = (s.read_config(n) for n in ("score_weights", "expense_ratios", "screener"))
        new = seeds.CONFIG_DEFAULTS
        assert sw["weights"] == new["score_weights"]["weights"]
        assert sw["cap_rate_thresholds"] == new["score_weights"]["cap_rate_thresholds"]
        assert "Cap Rate" not in sw["thresholds"]
        assert sw["thresholds"]["DOM"] == [0.0, 200.0]                 # kept as saved
        assert sw["city_score_weights"]["act_cap"] == 0.5              # city ranking untouched
        assert er["by_type"] == {**new["expense_ratios"]["by_type"], "warehouse": 0.2}
        assert er["ranges"]["office"] == [0.1, 0.9]                    # warning ranges kept
        assert sc["mixed_use_commercial_gross_expense_ratio"] == 0.40
        assert (sc["dscr_warning_uncovered"], sc["dscr_warning_thin"]) == (1.0, 1.2)

    def test_previous_settings_are_in_the_backup(self, tmp_path):
        path, old = self._old_db(tmp_path)
        DataStore(properties_path=path).load_properties()
        backup, = glob.glob(str(tmp_path / "properties.backup-schema-v9-*.db"))
        conn = sqlite3.connect(backup)
        saved = json.loads(conn.execute(
            "SELECT json FROM config WHERE name='score_weights'").fetchone()[0])
        conn.close()
        assert saved == old["score_weights"]

    def test_requests_reanalysis_once(self, tmp_path):
        rec = _run(_record()).to_record()
        path, _ = self._old_db(tmp_path, [rec])
        s = DataStore(properties_path=path)
        assert "NNN" in s.reanalysis_pending()
        s.clear_reanalysis_pending()
        assert DataStore(properties_path=path).reanalysis_pending() is None

    def test_later_edits_survive_the_next_start(self, tmp_path):
        path, _ = self._old_db(tmp_path)
        s = DataStore(properties_path=path)
        doc = s.read_config("score_weights"); doc["cap_rate_thresholds"]["office"] = [6, 9]
        s.write_config("score_weights", doc)
        again = DataStore(properties_path=path).read_config("score_weights")
        assert again["cap_rate_thresholds"]["office"] == [6, 9]
