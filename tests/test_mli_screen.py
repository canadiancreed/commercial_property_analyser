"""CMHC MLI cash-cap screen (analysis/mli_screen.py) + median income loader."""
import copy

import pytest

from analysis import mli_screen as ms
from analysis import median_income as mi
from analysis.mortgage import amortization_payment
from data import seeds


@pytest.fixture
def cfg():
    return copy.deepcopy(seeds.CONFIG_DEFAULTS["mli_screen"])


def _income(value=60000.0, level="exact"):
    return {"income": value, "level": level, "centre": "Testville", "province": "ON",
            "data_year": 2021, "source": "test.xlsx"}


def _rents(affordable, total, threshold):
    """``affordable`` units at the threshold, the rest $1 over it."""
    out = []
    if affordable:
        out.append({"label": "1BR", "count": affordable, "monthly": threshold})
    if total - affordable:
        out.append({"label": "2BR", "count": total - affordable, "monthly": threshold + 1})
    return out


# ── A) affordability boundaries ───────────────────────────────────────────

THRESH = 60000 * 0.30 / 12   # $1,500/mo


@pytest.mark.parametrize("affordable,points", [
    (3, None), (4, 50), (5, 50), (6, 70), (7, 70), (8, 100), (10, 100)])
def test_affordability_boundaries_40_60_80(cfg, affordable, points):
    a = ms.affordability(_rents(affordable, 10, THRESH), _income(), cfg)
    assert a["verifiable"]
    assert a["threshold"] == pytest.approx(1500)
    assert a["affordable_units"] == affordable
    assert a["points"] == points


def test_rent_exactly_at_threshold_counts_affordable(cfg):
    a = ms.affordability([{"label": "1BR", "count": 5, "monthly": 1500.0}], _income(), cfg)
    assert a["affordable_share"] == 1.0 and a["points"] == 100


def test_tier_terms_match_spec(cfg):
    assert ms.tier_terms(100, cfg) == {"tier": "MLI Select 100 pts", "points": 100,
                                       "max_ltv": 0.95, "amort_years": 50}
    assert ms.tier_terms(70, cfg)["max_ltv"] == 0.95 and ms.tier_terms(70, cfg)["amort_years"] == 45
    assert ms.tier_terms(50, cfg)["max_ltv"] == 0.85 and ms.tier_terms(50, cfg)["amort_years"] == 40
    assert ms.tier_terms(None, cfg)["tier"] == "MLI Standard"


def test_vacant_units_reported_both_ways(cfg):
    # 10 units, 6 affordable (70 pts if all rented); 2 vacant.
    a = ms.affordability(_rents(6, 10, THRESH), _income(), cfg, vacant_units=2)
    w = a["both_ways"]
    # rented units keep the 60% mix: round(6 * 8/10) = 5 affordable rented
    assert w["vacant_affordable"]["affordable_units"] == 7
    assert w["vacant_affordable"]["points"] == 70
    assert w["vacant_not_affordable"]["affordable_units"] == 5
    assert w["vacant_not_affordable"]["points"] == 50
    assert a["points"] == 50          # financing uses the conservative case


def test_missing_income_data_is_unverifiable(cfg):
    a = ms.affordability(_rents(10, 10, THRESH), None, cfg)
    assert not a["verifiable"] and a["points"] is None
    assert "no median renter income" in a["reason"]


def test_unit_type_without_rent_is_unverifiable(cfg):
    a = ms.affordability([{"label": "1BR", "count": 5, "monthly": None}], _income(), cfg)
    assert not a["verifiable"] and "1BR" in a["reason"]


# ── B) normalized NOI ─────────────────────────────────────────────────────

def test_no_expenses_uses_ratio_and_flags(cfg):
    n = ms.normalized_noi(100000, 10, cfg, property_taxes=8000)
    assert n["estimated_expenses"]
    assert n["vacancy"] == pytest.approx(3000)
    assert n["egi"] == pytest.approx(97000)
    assert n["expenses"] == pytest.approx(97000 * 0.40)   # tax alone is not a statement
    assert n["noi"] == pytest.approx(97000 * 0.60)


def test_ad_expenses_get_missing_items_added(cfg):
    n = ms.normalized_noi(100000, 10, cfg, other_income=2000,
                          ad_expenses={"Insurance": 5000, "Utilities": 9000},
                          property_taxes=8000)
    assert not n["estimated_expenses"]
    egi = 102000 * 0.97
    lines = n["expense_lines"]
    assert lines["property taxes (ad)"] == 8000
    assert lines["management (assumed)"] == pytest.approx(egi * 0.05)
    assert lines["replacement reserve (assumed)"] == 5000
    assert lines["repairs & maintenance (assumed)"] == 10000
    assert set(n["added_items"]) == {"management", "replacement reserve", "repairs & maintenance"}
    assert n["noi"] == pytest.approx(egi - (5000 + 9000 + 8000 + egi * 0.05 + 5000 + 10000))


def test_ad_listed_items_are_not_double_counted(cfg):
    n = ms.normalized_noi(100000, 10, cfg, ad_expenses={
        "Property Management": 4000, "Repairs and maintenance": 7000,
        "Capital reserve": 3000, "Property tax": 9000}, property_taxes=8000)
    assert n["added_items"] == []
    assert n["expenses"] == 23000


# ── C) premium and loan limits ────────────────────────────────────────────

def test_premium_schedule(cfg):
    # Standard 85% / 40 yr: 5.35% + 3 x 0.25% surcharge, no discount
    assert ms.premium_rate(0.85, 40, None, cfg) == pytest.approx(0.0610)
    # Select 100 pts at 95% / 50 yr: (6.15% + 1.25%) x (1 - 30%)
    assert ms.premium_rate(0.95, 50, 100, cfg) == pytest.approx(0.0518)
    # Select 70 pts at 90% / 45 yr: (5.90% + 1.00%) x 0.8
    assert ms.premium_rate(0.90, 45, 70, cfg) == pytest.approx(0.0552)
    assert ms.premium_rate(0.60, 25, None, cfg) == pytest.approx(0.0260)


STD = {"tier": "MLI Standard", "points": None, "max_ltv": 0.85, "amort_years": 40}


def test_ltv_on_price_binds(cfg):
    L = ms.loan_limits(1_000_000, 100_000, STD, cfg, 0.07)
    assert L["binding"] == "ltv_price"
    assert L["base_loan"] == pytest.approx(850_000)


def test_lending_value_binds(cfg):
    L = ms.loan_limits(1_600_000, 100_000, STD, cfg, 0.07)
    assert L["binding"] == "ltv_lending_value"
    assert L["lending_value"] == pytest.approx(100_000 / 0.07)
    assert L["base_loan"] == pytest.approx(0.85 * 100_000 / 0.07)


def test_dcr_binds_and_lands_on_min_dcr(cfg):
    L = ms.loan_limits(2_000_000, 100_000, STD, cfg, 0.04)   # high lending value
    assert L["binding"] == "dcr"
    assert L["dcr"] == pytest.approx(1.10, abs=1e-6)
    # debt service is on loan + premium
    assert L["total_loan"] == pytest.approx(L["base_loan"] * (1 + L["premium_rate"]))
    ads = amortization_payment(L["total_loan"], 0.0475, 480, "semi-annual") * 12
    assert L["annual_debt_service"] == pytest.approx(ads)


def test_net_worth_binds(cfg):
    cfg["borrower_net_worth"] = 200_000
    L = ms.loan_limits(1_000_000, 100_000, STD, cfg, 0.07)
    assert L["binding"] == "net_worth"
    assert L["base_loan"] == pytest.approx(800_000)


def test_premium_band_follows_effective_ltv(cfg):
    # Lending value binds -> effective LTV on the lending value is still 85%
    L = ms.loan_limits(1_600_000, 100_000, STD, cfg, 0.07)
    assert L["effective_ltv"] == pytest.approx(0.85)
    assert L["premium_rate"] == pytest.approx(0.0610)
    # Net worth binds at 800k on a 1.0M price -> 80% band (4.35% + 0.75%)
    cfg["borrower_net_worth"] = 200_000
    L = ms.loan_limits(1_000_000, 100_000, STD, cfg, 0.07)
    assert L["effective_ltv"] == pytest.approx(0.80)
    assert L["premium_rate"] == pytest.approx(0.0510)


# ── D) cash and max price ─────────────────────────────────────────────────

def test_max_price_closed_form_when_ltv_binds(cfg):
    p = ms.max_affordable_price(1_000_000, STD, cfg, 0.07)   # NOI huge: only LTV binds
    assert p == pytest.approx(100_000 / (1 - 0.85 + 0.035), abs=100)


def test_max_price_respects_cash_cap(cfg):
    p = ms.max_affordable_price(60_000, STD, cfg, 0.07)
    cash = lambda x: ms.cash_required(x, ms.loan_limits(x, 60_000, STD, cfg, 0.07)["base_loan"], cfg)
    assert cash(p) <= cfg["cash_cap"]
    assert cash(p + 200) > cfg["cash_cap"]


# ── per-listing screen ────────────────────────────────────────────────────

class FakeResolver:
    def __init__(self, gross, rents):
        self.gross, self.rents = gross, rents

    def resolve(self, prop):
        return self.gross, []

    def unit_rents(self, prop):
        return copy.deepcopy(self.rents)


def _record(units=10, price=1_000_000, **extra):
    r = {"address": "1 Test St", "city": "Testville", "province": "ON",
         "property_type": "Multi-Family", "asking_price": price, "status": "active",
         "unit_mix": {"one_br": units, "floors": 3}}
    r.update(extra)
    return r


def _income_doc(value=60000.0):
    return {"_meta": {"data_year": 2021, "file": "t.xlsx"},
            "centres": {"testville|ON": {"income": value, "name": "Testville"}},
            "provinces": {}}


def _mkt(units, monthly):
    return [{"unit_type": "one_br", "label": "1BR", "count": units, "monthly": monthly,
             "source": "Testville market"}]


def test_under_five_units_not_eligible(cfg):
    r = ms.screen_property(_record(units=4), FakeResolver(60000, _mkt(4, 1250)), cfg, _income_doc())
    assert r["flag"] == ms.FLAG_NOT_ELIGIBLE


def test_select_tier_listing_fits_and_carries_commitment_flag(cfg):
    rec = _record(units=10, price=1_000_000)
    r = ms.screen_property(rec, FakeResolver(10 * 1400 * 12, _mkt(10, 1400)), cfg, _income_doc())
    assert r["terms"]["points"] == 100
    assert "AFFORDABILITY_COMMITMENT_10YR" in r["flags"]
    assert "MARKET_RENTS" in r["flags"] and "ESTIMATED_EXPENSES" in r["flags"]
    assert r["flag"] in (ms.FLAG_FITS, ms.FLAG_OVER, ms.FLAG_FAILS_DCR)
    names = {a["name"] for a in r["assumptions"]}
    assert {"vacancy", "expense ratio", "lending cap rate", "underwriting rate",
            "borrower net worth", "closing costs", "cash cap", "median renter income"} <= names


def test_missing_market_income_runs_at_standard(cfg):
    rec = _record(units=10, price=600_000)
    r = ms.screen_property(rec, FakeResolver(10 * 1400 * 12, _mkt(10, 1400)), cfg,
                           {"centres": {"other|ON": {"income": 1, "name": "x"}}, "provinces": {}})
    assert r["flag"] == ms.FLAG_UNVERIFIABLE
    assert r["terms"]["tier"] == "MLI Standard"
    assert "NO_INCOME_DATA" in r["flags"]
    assert r["cash_flag"] in (ms.FLAG_FITS, ms.FLAG_OVER, ms.FLAG_FAILS_DCR)


def test_ad_total_rent_is_split_by_market_rents(cfg):
    rec = _record(units=10, residential_rent=120_000, residential_rent_user_entered=True)
    # market says $1,400 x 10; the ad total is $1,000/unit/mo -> scaled down
    r = ms.screen_property(rec, FakeResolver(120_000, _mkt(10, 1400)), cfg, _income_doc())
    assert "AD_TOTAL_ALLOCATED" in r["flags"]
    assert r["affordability"]["by_type"][0]["monthly"] == pytest.approx(1000)
    assert r["gross"] == pytest.approx(120_000)


def test_ad_total_with_no_market_rents_splits_equally(cfg):
    rec = _record(units=10, residential_rent=120_000, residential_rent_user_entered=True)
    rents = [{"unit_type": "one_br", "label": "1BR", "count": 10, "monthly": None,
              "source": "no rate"}]
    r = ms.screen_property(rec, FakeResolver(120_000, rents), cfg, _income_doc())
    assert "AD_TOTAL_EQUAL_SPLIT" in r["flags"]
    assert r["affordability"]["verifiable"]


def test_ad_noi_reported_next_to_normalized(cfg):
    rec = _record(units=10, ad_noi=90_000)
    r = ms.screen_property(rec, FakeResolver(10 * 1400 * 12, _mkt(10, 1400)), cfg, _income_doc())
    assert r["ad_cap_rate"] == pytest.approx(9.0)
    assert r["cap_rate"] == pytest.approx(r["noi"] / 1_000_000 * 100)


def test_placeholder_price_skipped(cfg):
    r = ms.screen_property(_record(price=1), FakeResolver(1, _mkt(10, 1400)), cfg, _income_doc())
    assert r["flag"] == ms.FLAG_NO_PRICE


def test_dcr_failure_flag_when_income_cannot_carry_loan(cfg):
    rec = _record(units=10, price=3_000_000)
    r = ms.screen_property(rec, FakeResolver(10 * 900 * 12, _mkt(10, 900)), cfg, _income_doc())
    assert r["loan"]["binding"] in ("dcr", "ltv_lending_value")
    assert r["flag"] in (ms.FLAG_FAILS_DCR, ms.FLAG_OVER)
    cfg["lending_cap_rate"]["default"] = 0.02          # lending value no longer binds
    r = ms.screen_property(rec, FakeResolver(10 * 900 * 12, _mkt(10, 900)), cfg, _income_doc())
    assert r["loan"]["binding"] == "dcr"
    assert r["flag"] == ms.FLAG_FAILS_DCR


def test_bulk_ranks_fits_by_cap_then_max_price(cfg):
    recs = [_record(units=10, price=p) for p in (500_000, 450_000, 2_000_000)]
    for i, r in enumerate(recs):
        r["address"] = f"{i} Test St"
    out = ms.screen_all(recs, FakeResolver(10 * 1000 * 12, _mkt(10, 1000)), cfg, _income_doc())
    fits = out["ranked"]
    assert [x["address"] for x in fits] == ["1 Test St", "0 Test St"]   # higher cap first
    assert out["counts"][ms.FLAG_FITS] == 2


# ── median income loader ──────────────────────────────────────────────────

def test_match_market_levels(make_store):
    import analysis.vacancy_resolver as vr
    store = make_store()
    store.write_config("geographic_crosswalk", {
        "csd": {"1": {"name": "Suburbia", "cma_ca_code": "9", "province": "ON"}},
        "cma_ca": {"9": {"name": "Bigcity", "type": "CMA", "province": "ON"}},
        "name_index": {"suburbia|ON": "1"}})
    vr.set_store(store)
    vr.reset_cache()
    doc = {"_meta": {"data_year": 2021, "file": "t.xlsx"},
           "centres": {"bigcity|ON": {"income": 55000, "name": "Bigcity"},
                       "st johns|NL": {"income": 41000, "name": "St. John's"}},
           "provinces": {"ON": {"income": 50000}}}
    assert mi.match_market("Bigcity", "ON", doc)["level"] == "exact"
    assert mi.match_market("St. John's", "Newfoundland and Labrador", doc)["income"] == 41000
    m = mi.match_market("Suburbia", "ON", doc)
    assert m["level"] == "comparable_centre" and m["income"] == 55000
    assert mi.match_market("Nowhere", "ON", doc)["level"] == "provincial"
    assert mi.match_market("Nowhere", "BC", doc) is None
    assert mi.match_market("Bigcity", "ON", None) is None or mi.load_income_data() is None


def test_parse_income_rows_province_headers_and_year():
    rows = [
        ["Median before-tax renter household income, 2021 Census"],
        [None],
        ["Centre", "Median income ($)"],
        ["Ontario", 52000],
        ["Kingston (CMA)", "$48,500"],
        ["Barrie", 61000.0],
        ["British Columbia", 58000],
        ["Kelowna, BC", 57000],
        ["Footnote: source CMHC", None],
    ]
    doc = mi.parse_income_rows(rows, file_name="median-income.xlsx")
    assert doc["_meta"]["data_year"] == 2021
    assert doc["provinces"]["ON"]["income"] == 52000
    assert doc["centres"]["kingston|ON"]["income"] == 48500
    assert doc["centres"]["barrie|ON"]["income"] == 61000
    assert doc["centres"]["kelowna|BC"]["income"] == 57000


def test_parse_income_rows_rejects_unknown_layout():
    with pytest.raises(mi.IncomeFileError):
        mi.parse_income_rows([["a", "b"], [1, 2]])


def test_import_round_trip_through_store(make_store, tmp_path):
    import zipfile
    path = tmp_path / "inc.xlsx"
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetData>'
             '<row r="1"><c r="A1" t="inlineStr"><is><t>Centre</t></is></c>'
             '<c r="B1" t="inlineStr"><is><t>Median renter income 2021</t></is></c></row>'
             '<row r="2"><c r="A2" t="inlineStr"><is><t>Ontario</t></is></c><c r="B2"><v>52000</v></c></row>'
             '<row r="3"><c r="A3" t="s"><v>0</v></c><c r="B3"><v>48500</v></c></row>'
             '</sheetData></worksheet>')
    shared = ('<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<si><t>Kingston</t></si></sst>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/sharedStrings.xml", shared)
    store = make_store()
    mi.set_store(store)
    try:
        doc = mi.import_income_file(store, str(path))
        assert doc["_meta"]["data_year"] == 2021
        loaded = mi.load_income_data(force_reload=True)
        assert loaded["centres"]["kingston|ON"]["income"] == 48500
        assert mi.match_market("Kingston", "ON")["level"] == "exact"
    finally:
        mi.set_store(None)


# ── report + rent resolver ────────────────────────────────────────────────

def test_report_renders_with_and_without_income_data(cfg):
    from reporting.mli_screen_report import MLIScreenReportGenerator
    recs = [_record(units=10, price=500_000), _record(units=3)]
    out = ms.screen_all(recs, FakeResolver(120_000, _mkt(10, 1000)), cfg, _income_doc())
    html = MLIScreenReportGenerator().render(out, {"file": "t.xlsx", "data_year": 2021,
                                                   "imported_at": "2026-11-27", "centres": 1}, cfg)
    assert "Cash-Cap Screen" in html and "data year 2021" in html and "1 Test St" in html
    out = ms.screen_all(recs, FakeResolver(120_000, _mkt(10, 1000)), cfg, None)
    html = MLIScreenReportGenerator().render(out, None, cfg)
    assert "No CMHC median renter income data imported" in html


def test_unit_rents_price_like_the_rent_total():
    from analysis.rent_resolver import RentResolver
    from models.property_input import PropertyInput, UnitMix

    class Res:
        def get_rates(self, city, prov):
            return {"one_br": 1200.0, "two_br": 1500.0, "unknown": None}

    rr = RentResolver(None, Res())
    prop = PropertyInput(original_price=1, asking_price=1, total_sq_ft=0, property_taxes=0,
                         down_payment_pct=0.2, interest_rate=0.05, term_years=25,
                         city="Testville", province="ON", property_type="Multi-Family",
                         unit_mix=UnitMix(one_br=2, two_br=3, three_br=1))
    rents = {u["unit_type"]: u for u in rr.unit_rents(prop)}
    assert rents["one_br"]["monthly"] == 1200 and rents["two_br"]["monthly"] == 1500
    assert rents["three_br"]["monthly"] == pytest.approx(1350)   # city average fallback
    total, _ = rr.resolve(prop)
    assert total == pytest.approx(sum(u["monthly"] * u["count"] * 12 for u in rents.values()))
