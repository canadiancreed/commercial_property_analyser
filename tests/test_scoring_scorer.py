import json
import os
import pytest
from scoring.scorer import PropertyScorer
from analysis.metrics.returns import METRIC_MARKET_STALENESS
from analysis.underwriting_config import load_underwriting_config


def _scored_record(cap=7.0, coc=8.0, dscr=1.4, irr=12.0, em=1.8,
                   cf=15_000, drop=5.0, dom=90, robustness=60.0):
    rec = {
        "city": "Ottawa",
        "province": "ON",
        "asking_price": 500_000,
        "original_price": 530_000,
        "interest_rate": 0.055,
        "down_payment_pct": 0.25,
        "annual_rent": 60_000,
        "commercial_rent": 60_000,
        "residential_rent": 0,
        "results": [
            {"metric": "Cap Rate",        "value": f"{cap}%",           "grade": "GOOD"},
            {"metric": "CoCR",            "value": f"{coc}%",           "grade": "GOOD"},
            {"metric": "DSCR",            "value": f"{dscr}",           "grade": "GOOD"},
            {"metric": "IRR (10-Yr)",     "value": f"{irr}%",           "grade": "GOOD"},
            {"metric": "Equity Multiple", "value": f"{em}x",            "grade": "GOOD"},
            {"metric": "Annual Cash Flow","value": f"${cf}",            "grade": "GOOD"},
            {"metric": "Price Drop %",    "value": f"{drop}%",          "grade": "GOOD"},
            {"metric": METRIC_MARKET_STALENESS,"value": f"{dom} Days",       "grade": "GOOD"},
            {"metric": "NOI",             "value": "$36,000.00",        "grade": "GOOD"},
        ],
    }
    # Fix 6: financing-robustness is stored top-level. robustness=None simulates a
    # stored record analysed BEFORE the factor existed (the key is truly absent).
    if robustness is not None:
        rec["financing_robustness"] = robustness
    return rec


# ── Config ────────────────────────────────────────────────────────────────────

class TestConfig:
    def test_load_config_defaults(self, make_store):
        scorer = PropertyScorer(make_store())
        cfg = scorer.load_config()
        assert "weights" in cfg
        assert "thresholds" in cfg
        assert "Cap Rate" in cfg["weights"]

    def test_config_weights_sum_to_1(self, make_store):
        # Price Drop / DOM are intentionally weighted 0 here — they carry no
        # fixed sign, so they no longer feed the raw score directly and
        # instead amplify the confidence axis (scoring/scorer.py market-signal
        # logic).
        scorer = PropertyScorer(make_store())
        cfg = scorer.load_config()
        assert cfg["weights"]["Price Drop"] == 0.0
        assert cfg["weights"]["DOM"] == 0.0
        total = sum(cfg["weights"].values())
        assert total == pytest.approx(1.0, abs=0.001)


# ── score_property ─────────────────────────────────────────────────────────────

class TestScoreProperty:
    def test_returns_none_score_without_income_metric(self, make_store):
        scorer = PropertyScorer(make_store())
        p = {"results": [{"metric": "Loan Amount", "value": "$400k", "grade": "INFO"}]}
        result = scorer.score_property(p)
        assert result["score"] is None

    def test_returns_score_with_income(self, make_store):
        scorer = PropertyScorer(make_store())
        result = scorer.score_property(_scored_record())
        assert result["score"] is not None
        assert 0 <= result["score"] <= 100

    def test_score_in_range(self, make_store):
        store = make_store()
        store.save_city_distance("Ottawa", {"distance_km": 0, "nearest_centre": "Ottawa"})
        result = PropertyScorer(store).score_property(
            _scored_record(cap=11.0, coc=20.0, dscr=2.0, irr=25.0, em=3.0, cf=50_000,
                           drop=15.0, dom=180, robustness=100.0))
        assert result["score"] >= 95.0

    def test_poor_metrics_low_score(self, make_store):
        scorer = PropertyScorer(make_store())
        result = scorer.score_property(_scored_record(cap=2.0, coc=0.0, dscr=0.5,
                                                       irr=0.0, em=0.5, cf=-10_000,
                                                       drop=0.0, dom=0))
        assert result["score"] < 30

    def test_breakdown_keys(self, make_store):
        scorer = PropertyScorer(make_store())
        result = scorer.score_property(_scored_record())
        for key in ("Cap Rate", "CoCR", "DSCR", "IRR", "Equity Multiple",
                    "Cash Flow", "Price Drop", "DOM"):
            assert key in result["breakdown"]

    # ── Financing Robustness: pending vs measured ────────────────────────────
    def test_missing_robustness_reads_as_pending_not_zero(self, make_store):
        """A stored record with no financing_robustness field is 'pending', not a
        real 0: the breakdown renders None (→ 'Pending re-analysis'), not 0.0."""
        scorer = PropertyScorer(make_store())
        result = scorer.score_property(_scored_record(robustness=None))
        assert result["robustness_pending"] is True
        assert result["breakdown"]["Financing Robustness"] is None

    def test_missing_robustness_renormalises_remaining_factors(self, make_store):
        """A pending record scores the SAME as if the robustness weight never
        existed (renormalised over the other factors) — never silently docked."""
        scorer = PropertyScorer(make_store())
        pending = scorer.score_property(_scored_record(robustness=None))
        silent0 = scorer.score_property(_scored_record(robustness=0.0))
        # Excluding-and-renormalising must NOT match substituting a real 0.
        assert pending["score"] > silent0["score"]
        # Manual renormalisation over the non-robustness active factors.
        W = scorer.load_config()["weights"]
        # Location is a Market Risk signal, excluded from the deal-quality weighting
        # (same as Financing Robustness when pending), so the manual renormalisation
        # must exclude it too.
        aw = {k: w for k, w in W.items()
              if w > 0 and k not in ("Financing Robustness", "Location")}
        bd = pending["breakdown"]
        manual = round(sum((bd[k] / 10.0) * w for k, w in aw.items()) / sum(aw.values()) * 10, 1)
        assert pending["raw_score"] == pytest.approx(manual, abs=0.05)

    def test_stored_zero_robustness_is_a_real_measurement(self, make_store):
        """A stored 0.0 is a genuine 'maximally fragile' measurement — kept, scored,
        and NOT flagged pending."""
        scorer = PropertyScorer(make_store())
        result = scorer.score_property(_scored_record(robustness=0.0))
        assert result["robustness_pending"] is False
        assert result["breakdown"]["Financing Robustness"] == 0.0

    # ── Covenant score cap (post-hoc gate) ───────────────────────────────────
    def test_covenant_cap_binds_on_below_covenant_high_scorer(self, make_store):
        """A deal below its covenant (DSCR 1.0 < default 1.10) but strong on
        returns is capped at 60 — projected IRR/EM can't lift it past the gate."""
        scorer = PropertyScorer(make_store())
        p = _scored_record(cap=9.0, coc=15.0, dscr=1.0, irr=20.0, em=3.0,
                           cf=50_000, drop=15.0, dom=180, robustness=100.0)
        result = scorer.score_property(p)
        assert result["covenant_capped"] is True
        assert result["score"] <= 60.0

    def test_covenant_cap_ignores_compliant_deal(self, make_store):
        """A covenant-compliant strong deal (DSCR 1.4 ≥ 1.10) keeps its high score."""
        scorer = PropertyScorer(make_store())
        p = _scored_record(cap=9.0, coc=15.0, dscr=1.4, irr=20.0, em=3.0,
                           cf=50_000, drop=15.0, dom=180, robustness=100.0)
        result = scorer.score_property(p)
        assert result["covenant_capped"] is False
        assert result["score"] > 60.0

    def test_covenant_cap_floors_nothing(self, make_store):
        """Below covenant but already weak (< 60): the cap does not bind and does
        not raise the score."""
        scorer = PropertyScorer(make_store())
        p = _scored_record(cap=2.0, coc=0.0, dscr=1.0, irr=0.0, em=0.5,
                           cf=-10_000, drop=0.0, dom=0, robustness=0.0)
        result = scorer.score_property(p)
        assert result["score"] < 60.0
        assert result["covenant_capped"] is False

    def test_covenant_cap_skips_missing_or_na_dscr(self, make_store):
        """A non-numeric DSCR ('N/A (no debt)') or an absent DSCR row must NOT
        trigger a cap — a missing value is not a covenant breach."""
        scorer = PropertyScorer(make_store())
        for mutate in (
            lambda p: [r.update({"value": "N/A (no debt)"})
                       for r in p["results"] if r["metric"] == "DSCR"],
            lambda p: p.__setitem__("results",
                                    [r for r in p["results"] if r["metric"] != "DSCR"]),
        ):
            p = _scored_record(cap=9.0, coc=15.0, dscr=2.0, irr=20.0, em=3.0,
                               cf=50_000, drop=15.0, dom=180, robustness=100.0)
            mutate(p)
            result = scorer.score_property(p)
            assert result["covenant_capped"] is False
            assert result["score"] > 60.0

    def test_metric_values_returned(self, make_store):
        scorer = PropertyScorer(make_store())
        result = scorer.score_property(_scored_record(cap=7.0, coc=8.0))
        assert result["cap_rate"] == pytest.approx(7.0)
        assert result["coc"] == pytest.approx(8.0)

    def test_empty_results_list(self, make_store):
        scorer = PropertyScorer(make_store())
        result = scorer.score_property({"results": []})
        assert result["score"] is None

    def test_location_score_with_distances(self, make_store):
        store = make_store()
        store.save_city_distance("Ottawa", {"distance_km": 50, "nearest_centre": "Ottawa"})
        result = PropertyScorer(store).score_property(_scored_record())
        assert result["dist_km"] == 50


# ── load_city_distances / demographics ─────────────────────────────────────────

class TestGeoData:
    def test_load_distances_empty_store(self, make_store):
        assert PropertyScorer(make_store()).load_city_distances() == {}

    def test_load_demographics_empty_store(self, make_store):
        assert PropertyScorer(make_store()).load_city_demographics() == {}


# ── solve_goals ─────────────────────────────────────────────────────────────

class TestSolveTargets:
    def test_returns_empty_when_no_score(self, make_store):
        scorer = PropertyScorer(make_store())
        result = scorer.solve_goals({"results": []}, lambda x: None, None, None)["perfect"]
        assert result == {}

    def test_returns_empty_when_score_perfect(self, make_store):
        scorer = PropertyScorer(make_store())
        p = _scored_record(cap=9.0, coc=15.0, dscr=2.0, irr=20.0, em=3.0,
                           cf=50_000, drop=15.0, dom=180)
        from unittest.mock import patch
        with patch.object(scorer, "score_property", return_value={"score": 100.0}):
            result = scorer.solve_goals(p, None, None, None)["perfect"]
        assert result == {}

    def test_solve_goals_calls_analyzer(self, make_store):
        """solve_goals should run binary search and return price/rent targets."""
        scorer = PropertyScorer(make_store())
        p = _scored_record(cap=3.0, coc=1.0, dscr=0.8, irr=2.0, em=0.9,
                           cf=-5000, drop=0.0, dom=10)

        from unittest.mock import MagicMock, patch
        mock_prop = MagicMock()
        mock_analyzer = MagicMock()
        mock_analyzer_instance = MagicMock()
        mock_analyzer_instance.to_record.return_value = {"results": [
            {"metric": "NOI",             "value": "$50000",    "grade": "GOOD"},
            {"metric": "Cap Rate",        "value": "9%",        "grade": "GOOD"},
            {"metric": "CoCR",            "value": "12%",       "grade": "GOOD"},
            {"metric": "DSCR",            "value": "2.0",       "grade": "GOOD"},
            {"metric": "IRR (10-Yr)",     "value": "20%",       "grade": "GOOD"},
            {"metric": "Equity Multiple", "value": "3x",        "grade": "GOOD"},
            {"metric": "Annual Cash Flow","value": "$50000",    "grade": "GOOD"},
            {"metric": "Price Drop %",    "value": "15%",       "grade": "GOOD"},
            {"metric": METRIC_MARKET_STALENESS,"value": "180 Days",  "grade": "GOOD"},
        ]}
        mock_analyzer.return_value = mock_analyzer_instance

        result = scorer.solve_goals(p, lambda rec: mock_prop, mock_analyzer, MagicMock())["perfect"]
        assert isinstance(result, dict)


# ── Market-signal confidence axis (DOM / Price Drop as amplifiers, not score inputs) ──

def _seed_geo(store, distance_km=10, population=500_000, growth=2.0):
    """Seed Ottawa distance + demographics into the store (v5.0.0: DB-backed)."""
    store.save_city_distance("Ottawa", {"distance_km": distance_km, "nearest_centre": "Ottawa"})
    store.save_city_demographics("Ottawa", {"population": population, "growth_pct_annual": growth})


class TestMarketSignalConfidence:

    def test_high_confidence_liquid_stale_and_dropped_no_penalty(self, make_store):
        store = make_store()
        _seed_geo(store, distance_km=5, population=1_000_000, growth=3.0)
        scorer = PropertyScorer(store)
        p = _scored_record(dom=200, drop=40.0)
        p["verified_income_pct"] = 100.0
        p["confidence_multiplier"] = 1.0
        result = scorer.score_property(p)
        assert result["market_signal_multiplier"] == pytest.approx(1.0)
        assert result["score"] == result["raw_score"]

    def test_thin_market_stale_and_dropped_does_not_dock_quality(self, make_store):
        """Market signals (thin market, stale DOM, large price drop) are reported on
        the SEPARATE Market Risk axis and must NOT subtract from the deal-quality
        score — a strong deal in a slow/thin market keeps its quality. The quality
        score carries only the income data-confidence haircut."""
        store = make_store()
        _seed_geo(store, distance_km=300, population=5_000, growth=-2.0)
        scorer = PropertyScorer(store)
        p = _scored_record(dom=200, drop=40.0)
        p["verified_income_pct"] = 40.0  # mostly imputed income
        p["confidence_multiplier"] = 0.90
        result = scorer.score_property(p)
        cfg = load_underwriting_config()
        # The market multiplier is still COMPUTED (surfaced on the Market Risk view) …
        assert result["market_signal_multiplier"] < 1.0
        assert result["market_signal_multiplier"] >= cfg["market_signal_confidence_floor"]
        # … but it no longer touches the quality score: that reflects only the
        # income-confidence haircut, nothing from DOM / price-drop / thin market.
        assert result["score"] == pytest.approx(round(result["raw_score"] * 0.90, 1))
        # The signal surfaces on the Market Risk axis instead.
        assert result["market_risk"]["grade"] == "thin"
        assert result["market_risk"]["would_have_docked_pct"] > 0

    def test_dom_and_drop_alone_do_not_move_score(self, make_store):
        """Stale DOM + severe price drop with everything else neutral (verified
        income, cap rate in range, liquid market) must not move the score —
        confirms these signals are amplifiers, not standalone inputs."""
        store = make_store()
        _seed_geo(store, distance_km=5, population=1_000_000, growth=3.0)
        scorer = PropertyScorer(store)
        stale_dropped = _scored_record(dom=200, drop=40.0)
        stale_dropped["verified_income_pct"] = 100.0
        stale_dropped["confidence_multiplier"] = 1.0
        normal = _scored_record(dom=30, drop=0.0)
        normal["verified_income_pct"] = 100.0
        normal["confidence_multiplier"] = 1.0
        result_stale = scorer.score_property(stale_dropped)
        result_normal = scorer.score_property(normal)
        assert result_stale["score"] == pytest.approx(result_normal["score"])

    def test_location_excluded_from_quality_and_axis_reported_separately(self, make_store):
        """The core promise of the two-axis split: an identical deal scores the SAME
        on quality whether its location is near a centre or far from one. Location
        carries weight 0 in the quality weights (no Location bar) and the market
        standing is reported on the separate Market Risk axis instead."""
        store = make_store()
        scorer = PropertyScorer(store)
        p = _scored_record()
        p["verified_income_pct"] = 100.0
        p["confidence_multiplier"] = 1.0
        _seed_geo(store, distance_km=5, population=500_000)
        r_near = scorer.score_property(dict(p))
        _seed_geo(store, distance_km=300, population=500_000)
        r_far = scorer.score_property(dict(p))
        # Location has no weight in the deal-quality axis …
        assert r_near["weights"].get("Location", 0) == 0
        # … so the same deal scores identically regardless of distance-to-centre …
        assert r_near["score"] == pytest.approx(r_far["score"])
        # … and the market standing lives on its own axis.
        assert r_near["market_risk"]["dist_km"] == 5
        assert r_far["market_risk"]["dist_km"] == 300

    def test_no_appetite_or_bias_terms_in_scoring_code(self):
        import re
        with open("scoring/scorer.py", encoding="utf-8") as f:
            src = f.read()
        assert not re.search(r"appetite|\bbias\b|preference", src, re.IGNORECASE)


# ── Construction-viability penalty ──────────────────────────────────────────────

class TestConstructionPenalty:
    """A property that needs construction is discounted by the share of TOTAL
    project cost that is construction (config-driven, capped): needing work to
    reach the income a turnkey building already produces makes it less of a
    viable business today, and stops leverage from flattering a development-style
    deal into an income-property score. No construction => no penalty."""

    def test_no_construction_no_penalty(self, make_store):
        scorer = PropertyScorer(make_store())
        rec = _scored_record()
        rec["construction_cost"] = 0
        res = scorer.score_property(rec)
        assert res["construction_share"] == 0.0
        assert res["construction_multiplier"] == 1.0
        # No construction, no confidence/market adjustment => score is the raw score.
        assert res["score"] == res["raw_score"]

    def test_construction_share_is_fraction_of_total_cost(self, make_store):
        scorer = PropertyScorer(make_store())
        rec = _scored_record()                # asking_price 500_000
        rec["construction_cost"] = 500_000    # share = 500k / 1,000,000 total = 0.5
        res = scorer.score_property(rec)
        assert res["construction_share"] == pytest.approx(0.5)

    def test_construction_reduces_score_by_config_haircut(self, make_store):
        scorer = PropertyScorer(make_store())
        base = scorer.score_property(_scored_record())        # no construction
        rec = _scored_record()
        rec["construction_cost"] = 500_000                    # share 0.5
        res = scorer.score_property(rec)

        cfg = load_underwriting_config()
        expected_hc = min(cfg["construction_penalty_max_haircut"],
                          cfg["construction_penalty_weight"] * 0.5)
        assert res["construction_multiplier"] == pytest.approx(1.0 - expected_hc, abs=1e-6)
        assert res["score"] < base["score"]
        assert res["score"] == pytest.approx(base["raw_score"] * (1.0 - expected_hc), abs=0.15)

    def test_penalty_is_capped(self, make_store):
        scorer = PropertyScorer(make_store())
        rec = _scored_record()
        rec["asking_price"] = 100_000
        rec["construction_cost"] = 9_900_000                  # share 0.99, well past the cap
        res = scorer.score_property(rec)
        cfg = load_underwriting_config()
        assert res["construction_multiplier"] == pytest.approx(
            1.0 - cfg["construction_penalty_max_haircut"], abs=1e-6)

    def test_heavier_construction_scores_lower(self, make_store):
        scorer = PropertyScorer(make_store())
        light = _scored_record(); light["construction_cost"] = 100_000
        heavy = _scored_record(); heavy["construction_cost"] = 1_000_000
        assert scorer.score_property(heavy)["score"] < scorer.score_property(light)["score"]
