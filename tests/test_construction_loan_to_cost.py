"""
v5.12.0 — construction is financed into the mortgage (loan-to-cost).

The July 2026 tests ported with this change cover MortgageCalculator,
CashFlowMetrics, the LTV identity and the score haircut in their own files. This
file covers what did not exist in July: the CMHC MLI Select pass, the upgrade of an
existing database (schema v9), and the end-to-end numbers on a worked example.
"""
import json
import sqlite3
from unittest.mock import MagicMock

import pytest

from analysis.analyzer import CommercialPropertyAnalyzer
from analysis.financing_config import resolve_financing
from analysis.rent_resolver import RentResolver
from analysis.underwriting_config import load_underwriting_config
from data import seeds
from data.store import DataStore
from models.property_input import PropertyInput, UnitMix
from scoring.scorer import PropertyScorer


def _analyze(price, construction, *, ptype="Office", rent=120_000, units=0):
    fin = resolve_financing(price, ptype, units)
    is_res = ptype == "Multi-Family"
    prop = PropertyInput(
        original_price=price, asking_price=price, total_sq_ft=6_000, property_taxes=9_000,
        down_payment_pct=fin["down_payment_pct"], interest_rate=fin["interest_rate"],
        term_years=fin["term_years"], hold_years=fin["hold_years"],
        property_type=ptype, construction_cost=construction,
        commercial_rent=None if is_res else rent, commercial_rent_user_entered=not is_res,
        residential_rent=rent if is_res else None, residential_rent_user_entered=is_res,
        unit_mix=UnitMix(one_br=units, floors=3) if units else None,
        city="Testville", province="ON", listing_date="2026-01-01",
    )
    return CommercialPropertyAnalyzer(prop, RentResolver(MagicMock(), MagicMock(), None)), fin


def _rows(analyzer):
    return {r.metric: r.value for r in analyzer.report()}


def _money(text):
    return float(text.replace("$", "").replace(",", "").split()[0])


# ── The model, end to end ─────────────────────────────────────────────────────

class TestWorkedExample:
    """$800,000 purchase + $200,000 construction = $1,000,000 project."""

    def test_loan_and_down_payment_are_sized_on_total_project_cost(self):
        a, fin = _analyze(800_000, 200_000)
        dp = fin["down_payment_pct"]
        assert a.mortgage.total_project_cost == 1_000_000
        assert a.mortgage.down_payment == pytest.approx(1_000_000 * dp)
        assert a.mortgage.loan_amount == pytest.approx(1_000_000 * (1 - dp))

    def test_cash_invested_is_the_down_payment_only(self):
        a, _ = _analyze(800_000, 200_000)
        assert a.cashflow.cash_invested == pytest.approx(a.mortgage.down_payment)

    def test_construction_is_never_added_as_cash_a_second_time(self):
        with_c, fin = _analyze(800_000, 200_000)
        assert with_c.cashflow.cash_invested < 800_000 * fin["down_payment_pct"] + 200_000

    def test_debt_service_carries_the_financed_construction(self):
        with_c, _ = _analyze(800_000, 200_000)
        without, _ = _analyze(800_000, 0)
        assert with_c.mortgage.annual_mortgage == pytest.approx(
            without.mortgage.annual_mortgage * 1_000_000 / 800_000, rel=1e-9)

    def test_loan_to_cost_plus_down_payment_is_one(self):
        a, fin = _analyze(800_000, 200_000)
        ltc = float(_rows(a)["Loan to Value"].rstrip("%")) / 100
        assert ltc + fin["down_payment_pct"] == pytest.approx(1.0, abs=1e-4)

    def test_report_shows_total_project_cost_not_total_cash_in(self):
        rows = _rows(_analyze(800_000, 200_000)[0])
        assert _money(rows["Total Project Cost"]) == 1_000_000
        assert _money(rows["Construction Cost"]) == 200_000
        assert "Total Cash In" not in rows

    def test_no_construction_is_the_ordinary_purchase(self):
        a, fin = _analyze(800_000, 0)
        assert a.mortgage.loan_amount == pytest.approx(800_000 * (1 - fin["down_payment_pct"]))
        rows = _rows(a)
        assert "Total Project Cost" not in rows and "Construction Cost" not in rows


# ── CMHC MLI Select pass (added after the July design) ────────────────────────

class TestSelectPass:
    def _mf(self, construction):
        a, fin = _analyze(3_000_000, construction, ptype="Multi-Family", rent=260_000, units=8)
        assert fin["select"], "fixture must be MLI-eligible"
        return a, fin

    def test_select_pass_runs_with_construction(self):
        a, _ = self._mf(500_000)
        assert a.select_mortgage is not None and a.select_cashflow is not None
        assert a.to_record()["select_results"]

    def test_select_financing_is_also_loan_to_cost(self):
        a, fin = self._mf(500_000)
        dp = fin["select"]["down_payment_pct"]
        assert a.select_mortgage.loan_amount == pytest.approx(3_500_000 * (1 - dp))
        assert a.select_cashflow.cash_invested == pytest.approx(3_500_000 * dp)

    def test_select_pass_unchanged_without_construction(self):
        a, fin = self._mf(0)
        dp = fin["select"]["down_payment_pct"]
        assert a.select_cashflow.cash_invested == pytest.approx(3_000_000 * dp)


# ── Score haircut on a stored record ──────────────────────────────────────────

class TestHaircutOnStoredRecord:
    def test_score_is_cut_by_the_construction_share(self, make_store):
        scorer = PropertyScorer(make_store())
        base = _analyze(800_000, 0)[0].to_record()
        base_score = scorer.score_property(base)
        rec = dict(base, construction_cost=200_000)       # same results, 20% of project cost
        cut = scorer.score_property(rec)
        assert cut["construction_share"] == pytest.approx(0.2)
        assert cut["construction_multiplier"] == pytest.approx(0.8)
        assert cut["score"] == pytest.approx(base_score["score"] * 0.8, abs=0.1)

    def test_market_signals_still_do_not_touch_the_quality_score(self, make_store):
        """The haircut joins the deal-quality axis; the market-signal multiplier stays
        off it (the two-axis split made after the July design)."""
        scorer = PropertyScorer(make_store())
        fresh = dict(_analyze(800_000, 200_000)[0].to_record(), city="Nowhere Remote")
        stale = dict(fresh, listing_date="2020-01-01")          # years on the market
        a, b = scorer.score_property(fresh), scorer.score_property(stale)
        assert a["construction_multiplier"] == b["construction_multiplier"] == pytest.approx(0.8)
        assert a["score"] == b["score"]


# ── Upgrading an existing database (schema v9) ────────────────────────────────

class TestMigrationV9:
    @staticmethod
    def _old_db(tmp_path, records=(), underwriting=None):
        path = str(tmp_path / "properties.db")
        s = DataStore(properties_path=path)
        for r in records:
            s.save_property(r)
        if underwriting is not None:
            s.write_config("underwriting", underwriting)
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA user_version = 8")
        conn.commit(); conn.close()
        return path

    @staticmethod
    def _rec(address, construction):
        return {"address": address, "listing_date": "2026-01-01", "status": "active",
                "asking_price": 500_000, "construction_cost": construction}

    def _pre_v9_underwriting(self):
        doc = json.loads(json.dumps(seeds.CONFIG_DEFAULTS["underwriting"]))
        for k in ("construction_penalty_weight", "construction_penalty_max_haircut",
                  "_construction_penalty_comment"):
            doc.pop(k)
        doc["noi_growth_default"] = 0.031          # a user edit that must survive
        return doc

    def test_existing_settings_gain_the_new_keys(self, tmp_path):
        path = self._old_db(tmp_path, [self._rec("A", 0)], self._pre_v9_underwriting())
        doc = DataStore(properties_path=path).read_config("underwriting")
        assert doc["construction_penalty_weight"] == 1.0
        assert doc["construction_penalty_max_haircut"] == 0.75

    def test_user_edits_survive_the_backfill(self, tmp_path):
        path = self._old_db(tmp_path, [self._rec("A", 0)], self._pre_v9_underwriting())
        assert DataStore(properties_path=path).read_config("underwriting")["noi_growth_default"] == 0.031

    def test_upgraded_settings_satisfy_the_loader(self, tmp_path):
        from analysis import underwriting_config
        path = self._old_db(tmp_path, [self._rec("A", 0)], self._pre_v9_underwriting())
        underwriting_config.set_store(DataStore(properties_path=path))
        try:
            assert load_underwriting_config(force_reload=True)["construction_penalty_weight"] == 1.0
        finally:
            underwriting_config.set_store(None)

    def test_reanalysis_is_flagged_when_a_listing_has_construction(self, tmp_path):
        path = self._old_db(tmp_path, [self._rec("A", 0), self._rec("B", 150_000),
                                       self._rec("C", 20_000)])
        reason = DataStore(properties_path=path).reanalysis_pending()
        assert "2 listing(s) with a construction cost" in reason

    def test_no_reanalysis_when_no_listing_has_construction(self, tmp_path):
        path = self._old_db(tmp_path, [self._rec("A", 0), self._rec("B", None)])
        assert "construction" not in DataStore(properties_path=path).reanalysis_pending()   # v12 asks

    def test_the_upgrade_is_backed_up_first(self, tmp_path):
        import glob
        path = self._old_db(tmp_path, [self._rec("B", 150_000)])
        DataStore(properties_path=path).load_properties()
        backups = glob.glob(str(tmp_path / "properties.backup-schema-v8-*.db"))
        assert len(backups) == 1
