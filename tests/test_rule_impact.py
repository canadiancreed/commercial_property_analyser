"""Tests for the financing what-if switches (financing_config.rules_disabled) and
the per-property score impact of the door-count financing rules (rule_impact)."""
from analysis.financing_config import RULE_CMHC_MLI, RULE_FIVE_PLUS, resolve_financing, rules_disabled
from analysis.rule_impact import SCORE_RULES, portfolio_scoring, rule_impacts
from reporting.regulation_report import RegulationReportGenerator, regulation_tags


def _prop(units=5, price=1_500_000, ptype="Multi-Family"):
    return {"address": "1 Main St", "listing_date": "2026-01-01", "city": "Ottawa",
            "province": "ON", "property_type": ptype, "status": "active",
            "asking_price": price, "total_sq_ft": 5000, "floors": 2,
            "unit_mix": {"one_br": units, "floors": 2}, "select_results": []}


class TestRulesDisabled:
    def test_five_plus_off_finances_as_1_to_4(self):
        assert resolve_financing(1_500_000, "Multi-Family", 5)["type_key"] == "multi_family_5plus"
        with rules_disabled(RULE_FIVE_PLUS):
            assert resolve_financing(1_500_000, "Multi-Family", 5)["type_key"] == "multi_family_1_4"
        # restored after the block
        assert resolve_financing(1_500_000, "Multi-Family", 5)["type_key"] == "multi_family_5plus"

    def test_cmhc_off_routes_conventional(self):
        assert resolve_financing(4_000_000, "Multi-Family", 12)["financing_scenario"] == "mli_standard"
        with rules_disabled(RULE_CMHC_MLI):
            f = resolve_financing(4_000_000, "Multi-Family", 12)
        assert f["financing_scenario"] == "type"
        assert f["type_key"] == "multi_family_5plus"
        assert "what-if" in f["mli_eligibility"]

    def test_switches_nest_and_unwind(self):
        with rules_disabled(RULE_CMHC_MLI):
            with rules_disabled(RULE_FIVE_PLUS):
                assert resolve_financing(4_000_000, "Multi-Family", 12)["type_key"] == "multi_family_1_4"
            assert resolve_financing(4_000_000, "Multi-Family", 12)["type_key"] == "multi_family_5plus"
        assert resolve_financing(4_000_000, "Multi-Family", 12)["financing_scenario"] == "mli_standard"


class _FakeAnalyzer:
    """Records which financing the pipeline resolved for the property."""
    def __init__(self, prop, resolver):
        self._f = resolve_financing(prop.asking_price, prop.property_type,
                                    prop.unit_mix.total_units)

    def to_record(self, existing=None):
        return {"scenario": self._f["financing_scenario"], "type_key": self._f["type_key"]}


class _FakeScorer:
    """70 on MLI, 50 on 5+ conventional, 60 on 1-4 residential terms."""
    def score_property(self, rec):
        if "scenario" not in rec:                    # a stored record → current score
            return {"score": 71.0}
        if rec["scenario"] == "mli_standard":
            return {"score": 70.0}
        return {"score": 60.0 if rec["type_key"] == "multi_family_1_4" else 50.0}


class TestRuleImpacts:
    def test_delta_is_without_minus_with_applied_to_current_score(self):
        out = rule_impacts(_prop(units=12, price=4_000_000), ["cmhc_mli", "fin_commercial", "gst_pbrh"],
                           None, _FakeScorer(), _FakeAnalyzer, current_score=72.0)
        assert set(out) == {"cmhc_mli", "fin_commercial"}       # display-only rule skipped
        assert out["cmhc_mli"] == {"score_without": 52.0, "delta": -20.0}     # 50 − 70
        assert out["fin_commercial"] == {"score_without": 62.0, "delta": -10.0}  # 60 − 70

    def test_nothing_when_no_score_or_no_financing_rule(self):
        assert rule_impacts(_prop(), ["cmhc_mli"], None, _FakeScorer(), _FakeAnalyzer, None) == {}
        assert rule_impacts(_prop(), ["on_bill23"], None, _FakeScorer(), _FakeAnalyzer, 50.0) == {}

    def test_analysis_failure_is_skipped(self):
        class Boom:
            def __init__(self, *a): raise ValueError("no market rent")
        assert rule_impacts(_prop(), ["cmhc_mli"], None, _FakeScorer(), Boom, 50.0) == {}

    def test_score_rules_match_report_flags(self):
        from reporting.regulation_report import RULES
        assert set(SCORE_RULES) == {r["id"] for r in RULES if r.get("affects_score")}

    def test_portfolio_scoring_feeds_the_report(self):
        p = _prop(units=12, price=4_000_000)
        scoring = portfolio_scoring([p], None, _FakeScorer(), _FakeAnalyzer)
        key = ("1 Main St", "2026-01-01")
        assert scoring[key]["score"] == 71.0
        assert scoring[key]["impacts"]["cmhc_mli"]["score_without"] == 51.0
        row = RegulationReportGenerator().build_rows([p], scoring)[0]
        assert row["score"] == 71.0
        assert row["impacts"]["cmhc_mli"]["delta"] == -20.0
        html = RegulationReportGenerator().render([p], scoring)
        assert '"has_scores": true' in html

    def test_tags_carry_score_without(self):
        tags = regulation_tags(_prop(units=12, price=4_000_000),
                               {"cmhc_mli": {"score_without": 51.0, "delta": -20.0}})
        mli = next(t for t in tags if t["name"].startswith("CMHC"))
        assert (mli["score_without"], mli["delta"]) == (51.0, -20.0)
        assert all("delta" not in t for t in tags if not t["name"].startswith("CMHC"))
