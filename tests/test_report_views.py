"""Tests for what the desktop app's portfolio reports show (reporting/report_views.py)."""

from types import SimpleNamespace

from analysis.metrics.proforma import annual_schedule
from analysis.metrics.sensitivity import irr_rent_exit_grid
from reporting import report_views as v
from reporting.pipeline_report import PipelineReportGenerator


def _view(rows, filters):
    return {"rows": rows, "filters": filters}


def test_band_and_blank_values():
    assert [v.band(x, 10, 5) for x in (10, 5, 4.9, None, float("nan"))] == [
        "good", "fair", "poor", "", ""]


def test_filters_drop_rows_with_no_value_only_when_set():
    view = _view([{"s": 60}, {"s": None}, {"s": 40}], [v._filter("s", "Score", "min")])
    assert len(v.filter_rows(view, {"s": None})) == 3
    assert v.filter_rows(view, {"s": 50}) == [{"s": 60}]


def test_max_and_pick_one_filters():
    view = _view([{"p": 5, "st": "Active"}, {"p": 9, "st": "inactive"}],
                 [v._filter("hi", "Max", "max", "p"), v._filter("st", "Status", "is")])
    assert v.filter_rows(view, {"hi": 6}) == [{"p": 5, "st": "Active"}]
    assert v.filter_rows(view, {"st": "active"}) == [{"p": 5, "st": "Active"}]


def test_cash_positive_filter_reads_the_chosen_occupancy():
    view = _view([{"cf100": 1, "cf75": -1}], [v._filter("at", "At", "cash_positive_at")])
    assert v.filter_rows(view, {"at": "100"}) and not v.filter_rows(view, {"at": "75"})


def _city(**kw):
    c = dict(city="A, ON", opportunity=54.5, total=3, active=2, inactive=1,
             active_prices=[100, 300], active_avg_price=200, active_deal_score=60,
             active_cap_rate=7.0, active_cash_on_cash=12.0, active_irr=12.0, active_dscr=1.3,
             active_price_drop=0, active_days_on_market=40, inactive_deal_score=30,
             inactive_cap_rate=5.0, inactive_cash_on_cash=2.0, cap_trend=1.0, confidence=0.4,
             best_score=80, population=60000, pop_growth=2.5, has_demo=True, quality_score=60,
             depth_score=40, type_counts={"Office": 1, "Retail": 2},
             factors=[{"label": "Cap", "source": "active", "weight": 0.5, "points": 10}])
    return {**c, **kw}


def test_city_price_range_recounts_and_reranks():
    cities = [_city(), _city(city="B, ON", active_prices=[900])]
    rows = v.city_rows(cities, {"price_min": 200})
    assert [(r["city"], r["active"], r["avg_price"], r["rank"]) for r in rows] == [
        ("A, ON", 1, 300, 1), ("B, ON", 1, 900, 2)]
    assert [r["city"] for r in v.city_rows(cities, {"price_max": 500})] == ["A, ON"]


def test_city_grade_follows_the_rounded_score():
    row = v.city_rows([_city()], {})[0]
    assert (row["opportunity"], row["grade"], row["types"]) == (55, "Good", "2 Retail, 1 Office")


def test_city_detail_explains_the_rank():
    c = _city()
    data = v.city_detail(c, v.city_rows([c], {})[0])
    assert "strong cap rate of 7.0%" in data["verdict"]["Strengths"]
    assert "limited data (3 properties)" in data["verdict"]["Headwinds"]
    assert data["factors"][0]["share"] == 1
    empty = _city(has_demo=False, active=0, active_prices=[], population=None, pop_growth=None,
                  cap_trend=None, active_days_on_market=None, active_cap_rate=None, factors=[])
    assert "no active listings" in v.city_detail(empty, v.city_rows([empty], {})[0])[
        "verdict"]["Headwinds"]


def _reg(units, rules, **kw):
    return {"units": units, "rules": rules, "applicable": ["a"], "impacts": {}, "province": "ON",
            "band": "1", "status": "active", **kw}


def test_regulation_maximum_counts_no_doors_as_zero():
    view = _view([_reg(None, []), _reg(9, ["a"])], [])
    assert len(v.regulation_base(view, {"max_doors": 5})) == 1
    assert v.regulation_rows(view["rows"], "any") == [view["rows"][1]]
    assert v.regulation_rows(view["rows"], None) == view["rows"]


def test_regulation_rule_effect_wording(monkeypatch):
    monkeypatch.setattr(v, "RULES", [{"id": "a", "affects_score": True}])
    rows = [_reg(9, ["a"], impacts={"a": {"delta": 2.0}}), _reg(9, ["a"], impacts={"a": {"delta": 0}})]
    rule = v.regulation_rules(rows)[0]
    assert (rule["hits"], rule["pool"], rule["effect_tone"]) == (2, 2, "poor")
    assert rule["effect"] == "Score +1.0 on average without it"
    assert rule["effect_note"] == "1 of 2 move, from ±0.0 to +2.0"


def test_regulation_bands_total_up():
    rows = v.regulation_bands([_reg(None, []), _reg(None, [], province="NS")])["rows"]
    assert [(r["province"], r["b0"], r["total"]) for r in rows] == [
        ("NS", 1, 1), ("ON", 1, 1), ("All", 2, 2)]


def test_sensitivity_marks_one_base_cell_and_colours_it():
    grid = irr_rent_exit_grid(SimpleNamespace(hold_years=5), year1_noi=100_000,
                              annual_mortgage=40_000, cash_invested=250_000, exit_price=1_400_000,
                              loan_balance=600_000, g=0.02, hold_years=5, price=1_250_000)
    data = v.sensitivity_grid({"score": 72, "asking": 1_250_000, "base_irr": 12.3, "base_em": 1.8,
                               "grid": grid})
    base = [c for r in data["rows"] for c in r["cells"] if c["base"]]
    assert len(base) == 1 and len(data["columns"]) == len(data["rows"][0]["cells"])


def test_heat_colours_follow_the_bands():
    assert v.heat_color(15) == v.HEAT[0][1]
    assert v.heat_color(-0.1) == v.HEAT[4][1]
    assert v.heat_color(None) == v.heat_color(-50) == v.HEAT[-1][1]


def test_proforma_starts_with_the_equity_and_ends_with_the_sale():
    schedule = annual_schedule(90_000, 48_000, 300_000, 0.02, 7, 1_400_000, 820_000)
    data = v.proforma_table({"schedule": schedule, "irr": 11.0, "em": 1.7, "equity": 300_000,
                             "growth": 0.02, "exit_price": 1_400_000, "net_sale": 580_000})
    assert data["rows"][0]["period"] == "Close" and data["rows"][0]["net"] == -300_000
    assert data["rows"][-1]["sale"] == 580_000 and data["rows"][1]["debt"] == -48_000


def test_comparison_marks_best_and_weakest():
    a = dict(address="A", city="X", score=80, price_psf=200, cap_rate=5.0)
    b = dict(address="B", city="X", score=60, price_psf=100, cap_rate=5.0)
    rows = {r["measure"]: r for r in v.comparison_table([a, b])["rows"]}
    assert rows["Score"]["_tone"] == {"d0": "good", "d1": "muted"}
    assert rows["Price / sq ft"]["_tone"] == {"d1": "good", "d0": "muted"}   # lower is better
    assert rows["Cap rate"]["_tone"] == {} and rows["IRR"]["d0"] == "—"


def test_pipeline_view_of_an_empty_portfolio():
    view = v.pipeline(PipelineReportGenerator.summarize([]))
    assert view["tiles"][0]["value"] == "0" and view["tiles"][2]["value"] == "—"


def _mli_row(**kw):
    return {"address": "1 St", "city": "X", "type": "Residential", "units": 6, "asking": 900_000,
            "flag": "FITS_CASH_CAP", "flags": ["ESTIMATED_EXPENSES"], "reason": None,
            "ad_cap_rate": None, "ad_noi": None, "cap_rate": 6.0, "noi": 54_000, "gross": 90_000,
            "vacancy": 2_000, "egi": 88_000, "expense_lines": {"Insurance": 5_000},
            "cash_required": 100_000, "cash_cap": 150_000, "max_price": 950_000,
            "asking_fits": True, "market": None, "terms": {"tier": "50 pts", "max_ltv": .95,
                                                           "amort_years": 40},
            "affordability": {"affordable_share": .5, "affordable_units": 3, "units": 6,
                              "threshold": 1200, "verifiable": True,
                              "by_type": [{"label": "2 bed", "count": 6, "monthly": 1100,
                                           "affordable": True}]},
            "loan": {"binding": "dcr", "limits": {"dcr": 800_000, "ltv_price": 855_000},
                     "lending_value": 900_000, "base_loan": 800_000, "effective_ltv": .889,
                     "premium_rate": .03, "premium": 24_000, "total_loan": 824_000,
                     "annual_debt_service": 45_000, "dcr": 1.1},
            "assumptions": [{"name": "vacancy", "value": .025}, {"name": "min DCR", "value": 1.1},
                            {"name": "cash cap", "value": 100_000}], **kw}


def test_mli_views_and_detail():
    over = _mli_row(address="2 St", flag="OVER_CASH_CAP", asking_fits=False, cap_rate=8.0)
    page = {"rows": [_mli_row(), over], "ranked": [0], "ranked_unv": [], "counts": {"NOT_ELIGIBLE": 4}}
    view = v.mli(page, None, {"cash_cap": 150_000})
    assert [r["address"] for r in view["views"]["all"]] == ["2 St", "1 St"]
    row = view["views"]["ranked"][0]
    assert (row["rank"], row["binds"], row["flag"]) == (1, "DCR", "Fits cash cap")
    assert view["warning"]
    data = v.mli_detail(_mli_row())
    assert [s[0] for s in data["sections"]] == ["Affordability", "Normalized NOI", "Loan", "Cash",
                                                 "Assumed inputs"]
    assert [(x["name"], x["value"]) for x in data["sections"][-1][2]] == [
        ("Vacancy", "2.5%"), ("Min DCR", "1.10"), ("Cash cap", "$100,000")]
    assert data["tags"] == ["Estimated expenses"]


def test_mli_detail_without_a_loan_gives_the_reason():
    data = v.mli_detail(_mli_row(loan=None, reason="No rent found"))
    assert data["reason"] == "No rent found" and data["sections"] == []
