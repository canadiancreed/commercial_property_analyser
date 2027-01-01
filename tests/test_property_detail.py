"""v6.4.0 — the contents of one property's detailed report (reporting/property_detail.py)."""
import pytest

from analysis.report_builder import build_report_row
from reporting import property_detail as d


def _row(scored=None, goals=None, **record):
    p = {"address": "1 Main St", "city": "Ottawa", "province": "ON", "property_type": "Retail",
         "asking_price": 500_000, "original_price": 550_000, "total_sq_ft": 2_000, **record}
    return build_report_row(p, scored or {}, goals or {})


def _values(lines):
    return {x["name"]: x["value"] for x in lines}


@pytest.mark.parametrize("label,tone", [
    ("FAIL: fails all realistic terms", "poor"), ("NO CELOC", "poor"), ("FAST CELOC", "good"),
    ("FAIR (Thin Margin)", "fair"), ("LENDER FRICTION", "fair"), ("ROBUST", "good"),
    ("INFO", "info"), (None, "info")])
def test_grade_tone(label, tone):
    assert d.grade_tone(label) == tone


def test_ramp_tone_uses_the_listing_ramp():
    ramps = {"cap_rate": [4, 9]}
    assert [d.ramp_tone("cap_rate", v, ramps) for v in (9, 5, 3, None)] == ["good", "fair", "poor", "info"]
    assert d.ramp_tone("irr", 10, ramps) == "info"


@pytest.mark.parametrize("score,label", [(None, "No analysis"), (80, "Excellent"), (60, "Good"),
                                         (40, "Fair"), (5, "Weak")])
def test_score_grade(score, label):
    assert d.score_grade(score)[0] == label


def test_unanalysed_listing_shows_only_score_and_price():
    row = _row()
    assert [t["name"] for t in d.headline(row)] == ["Score", "Asking"]
    assert d.metric_sections(row) == [] and d.score_bars(row) == [] and d.market_lines(row) == []
    assert d.target_cards(row) == [] and d.mli_select_line(row) is None


def test_headline_of_a_scored_listing():
    row = _row({"score": 80.2, "cap_rate": 9.1, "coc": 5, "irr": None, "cf_annual": -1500,
                "price_drop": 9.09, "ramps": {"cf_pct": [0, 5]}})
    tiles = {t["name"]: t for t in d.headline(row)}
    assert tiles["Score"]["value"] == "80/100"
    assert tiles["Asking"]["note"] == "9.09% below list"
    assert tiles["IRR"]["value"] == "—"
    assert (tiles["Annual cash flow"]["value"], tiles["Annual cash flow"]["tone"]) == ("-$1,500", "poor")


def test_property_lines():
    v = _values(d.property_lines(_row({"dist_km": 12, "dist_centre": "Ottawa"}, construction_cost=40_000)))
    assert v["Price / total sq ft"] == "$250"
    assert v["Construction"] == "+$40,000"
    assert v["Distance"] == "12 km to Ottawa"


def test_metric_sections_match_prefixes_and_split_notes():
    row = _row(results=[
        {"metric": "IRR (25-Yr)", "value": "18.48%", "grade": "GOOD"},
        {"metric": "Refi Headroom", "value": "$25 — more debt", "grade": "INFO"}])
    sections = {t: lines for t, _i, lines in d.metric_sections(row)}
    assert set(sections) == {"Returns", "Mortgage & financing"}
    assert sections["Returns"][0]["tone"] == "good"
    line = sections["Mortgage & financing"][0]
    assert (line["value"], line["note"]) == ("$25", "more debt")


def test_score_bars_skip_unweighted_and_keep_pending_last():
    row = _row({"breakdown": {"A": None, "B": 20, "C": 90, "Z": 50},
                "weights": {"A": 0.3, "B": 0.3, "C": 0.4, "Z": 0}})
    assert [(b["name"], b["value"]) for b in d.score_bars(row)] == [("C", 90), ("B", 20), ("A", None)]


def test_mli_select_line():
    row = _row({"mli_eligible": True, "select_score": 61.0, "select_gap": 3.25})
    assert d.mli_select_line(row)["value"] == "61 (+3.2)"


def test_market_lines():
    row = _row({"dom_band": "stale", "dom": 400, "price_drop": 1.5, "price_drop_band": "none",
                "liquidity_band": "thin", "verified_income_pct": 25, "deal_context_read": "Slow."})
    v = _values(d.market_lines(row))
    assert v["Income"] == "25% verified / 75% estimated" and v["Read"] == "Slow."


def test_regulation_lines_show_the_score_effect():
    row = _row({"score": 50})
    rule = {"name": "R", "jurisdiction": "ON", "detail": "5 units", "confidence": "Verified",
            "source": "https://example.com"}
    row["regulations"] = [rule, {**rule, "score_without": 54.0, "delta": 4.0}]
    plain, scored = d.regulation_lines(row)
    assert "effect" not in plain
    assert scored["effect"] == "Score 50.0 → 54.0 without this rule (+4.0)"
    assert scored["effect_tone"] == "poor"


def test_history_lines():
    row = _row()
    row["history"] = [{"kind": "listed", "date": "", "price": 550000},
                      {"kind": "price", "date": "2026-02-01", "price": 500000, "dir": "down"},
                      {"kind": "price", "date": "2026-03-01", "price": 500001, "dir": ""},
                      {"kind": "status", "date": "2026-04-01", "status": "inactive"}]
    lines = d.history_lines(row)
    assert [x["value"] for x in lines] == ["$550,000", "▼ $500,000", "$500,001", "inactive"]
    assert lines[1]["tone"] == "good"


def test_rent_lines_leave_out_warnings():
    assert d.rent_lines(_row(rent_breakdown=["Retail: $5", "  ⚠ x", ""])) == ["Retail: $5"]


def test_target_cards_single_changes():
    row = _row({"score": 40}, {"green": {"price": 400000, "rate": 0.0412},
                               "perfect": {"rent": 90000}})
    green, perfect = d.target_cards(row)
    assert _values(green["lines"]) == {"Asking price": "$400,000", "Interest rate": "4.12%"}
    assert "any one" in green["intro"] and "on its own" in perfect["intro"]
    assert perfect["lines"][0]["value"] == "$90,000/yr"


def test_target_cards_combination():
    route = [{"lever": "rent", "value": 50000, "today": 50000},
             {"lever": "rent", "value": 40000, "today": 50000},
             {"lever": "price", "value": 9, "today": 1},
             {"lever": "down_pct", "value": 0.25, "today": 0.35},
             {"lever": "construction", "value": 0, "today": 9}]
    way, why = d.target_cards(_row({"score": 40}, {"best": {"route": route, "reasons": ["A.", "B."]}}))
    assert [x["hint"] for x in way["lines"]] == [
        "confirm today's estimate and enter it", "no higher than", "a real price, around",
        "decrease to", "finished, or not needed"]
    assert why["title"] == "Why isn't one change enough for 100?" and why["text"] == "A. B."


def test_target_cards_at_100():
    assert d.target_cards(_row({"score": 100}))[0]["title"] == "Already scores 100/100"


def test_map_urls_carry_the_full_address():
    assert "1%20Main%20St%2C%20Ottawa%2C%20ON" in d.map_urls(_row())[0]
