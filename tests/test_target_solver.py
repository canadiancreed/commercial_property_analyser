"""v6.3.0 - "what would it take": every target shown must really reach its score."""
import copy
from unittest.mock import MagicMock

import pytest

from analysis import (expense_ratio_config, financing_config, screener_config,
                      underwriting_config)
from analysis.analyzer import CommercialPropertyAnalyzer
from analysis.rent_resolver import RentResolver
from analysis.report_builder import build_report_row, record_to_prop
from reporting.property_report import PropertyReportGenerator
from scoring.scorer import PropertyScorer
from scoring.target_solver import GREEN_SCORE, PERFECT_SCORE, TargetSolver


@pytest.fixture(autouse=True)
def _seed_config():
    mods = (expense_ratio_config, financing_config, screener_config, underwriting_config)
    for m in mods:
        m.set_store(None)
    yield
    for m in mods:
        m.set_store(None)


@pytest.fixture
def resolver():
    c = MagicMock(); c.get_rent_per_sqft.return_value = 16.0; c.get_rate_source.return_value = "Src"
    r = MagicMock(); r.get_rates.return_value = {"one_br": 1_000, "two_br": 1_300}
    return RentResolver(c, r, MagicMock())


def _record(resolver, **kw):
    rec = {
        "address": "1 Main St", "status": "active", "listing_date": "2026-01-01",
        "asking_price": 400_000, "original_price": 400_000, "total_sq_ft": 3_000,
        "property_taxes": 0, "city": "Ottawa", "province": "ON",
        "property_type": "Multi-Family", "lease_type": "Normal", "vacancy_rate": 0.03,
        "unit_mix": {"one_br": 3, "floors": 2}, "results": [], **kw}
    return CommercialPropertyAnalyzer(record_to_prop(rec), resolver).to_record(existing=rec)


COMMERCIAL = {"unit_mix": {"floors": 1}}
CASES = {
    "multi-family": {},
    "both rents typed in": dict(property_type="Mixed-Use", commercial_rent=16_000,
                                residential_rent=24_000, commercial_rent_user_entered=True,
                                residential_rent_user_entered=True),
    "city averages, mixed": dict(property_type="Mixed-Use"),
    "direct total": dict(property_type="Retail", annual_rent=30_000,
                         annual_rent_user_entered=True, **COMMERCIAL),
    "office": dict(property_type="Office", **COMMERCIAL),
    "tagged NNN": dict(property_type="Retail", lease_type="NNN", commercial_rent=20_000,
                       commercial_rent_user_entered=True, **COMMERCIAL),
}


def _score_as_entered(rec, lever, value, resolver, scorer):
    """What the app itself would score with the target typed in, independent of the solver."""
    rec = copy.deepcopy(rec)
    if lever == "price":
        rec["asking_price"] = value
    elif lever == "rent" and rec.get("annual_rent_user_entered"):
        rec["annual_rent"] = value
    elif lever == "rent":
        k = value / (rec["commercial_rent"] + rec["residential_rent"])
        for part in ("commercial_rent", "residential_rent"):
            if rec[part]:
                rec[part] *= k
                rec[f"{part}_user_entered"] = True
    prop = record_to_prop(rec)
    if lever == "rate":
        prop.interest_rate = value
    if lever == "down_pct":
        prop.down_payment_pct = value
    new = CommercialPropertyAnalyzer(prop, resolver).to_record(existing=rec)
    return scorer.score_property(new)["score"]


def _solve(rec, resolver, scorer):
    return scorer.solve_goals(rec, record_to_prop, CommercialPropertyAnalyzer, resolver)


@pytest.mark.parametrize("name", CASES)
def test_every_target_really_reaches_its_score(name, resolver, make_store):
    scorer = PropertyScorer(make_store())
    rec = _record(resolver, **CASES[name])
    before = copy.deepcopy(rec)
    goals = _solve(rec, resolver, scorer)
    assert rec == before                                   # the listing itself is not touched
    assert {"price", "rent"} <= set(goals["green"])
    for goal, needed in (("green", GREEN_SCORE), ("perfect", PERFECT_SCORE)):
        for lever, value in goals[goal].items():
            assert _score_as_entered(rec, lever, value, resolver, scorer) >= needed, (goal, lever)
    assert bool(goals["perfect"]) != bool(goals["best"])   # a 100 target, or why there is none


def test_interest_rate_and_down_payment_are_tried(resolver, make_store):
    """They come from Settings, so changing the record alone had no effect."""
    scorer = PropertyScorer(make_store())
    rec = _record(resolver, asking_price=300_000)
    solver = TargetSolver(scorer, rec, record_to_prop, CommercialPropertyAnalyzer, resolver)
    today = solver._trial()[0]
    assert solver._trial({"rate": 0.01})[0] > today
    assert solver._trial({"down_pct": 0.9})[0] != today
    assert "rate" in _solve(rec, resolver, scorer)["green"]


ROUTES = {
    "construction": dict(construction_cost=400_000),
    "cap rate far too high": dict(asking_price=90_000),
    "$1 placeholder price": dict(asking_price=1, original_price=1),
    "next to no rent": dict(property_type="Office", commercial_rent=500,
                            commercial_rent_user_entered=True, **COMMERCIAL),
}


@pytest.mark.parametrize("name", ROUTES)
def test_every_listing_has_a_route_to_100(name, resolver, make_store):
    """One change is not enough here, so the combination that is must be shown, with why."""
    scorer = PropertyScorer(make_store())
    rec = _record(resolver, **ROUTES[name])
    goals = _solve(rec, resolver, scorer)
    assert goals["perfect"] == {} and goals["best"]["reasons"]
    steps = {s["lever"]: s["value"] for s in goals["best"]["route"]}
    assert set(steps) <= {"construction", "price", "rent"}      # loan terms are left alone
    new = copy.deepcopy(rec)
    new["construction_cost"] = steps.get("construction", rec["construction_cost"])
    new["asking_price"] = steps.get("price", rec["asking_price"])
    if "rent" in steps:
        k = steps["rent"] / (rec["commercial_rent"] + rec["residential_rent"])
        for part in ("commercial_rent", "residential_rent"):
            if rec[part]:
                new[part] *= k
                new[f"{part}_user_entered"] = True
    prop = record_to_prop(new)
    new = CommercialPropertyAnalyzer(prop, resolver).to_record(existing=new)
    assert scorer.score_property(new)["score"] >= PERFECT_SCORE


@pytest.mark.parametrize("name,words", [
    ("construction", "Construction is"),
    ("next to no rent", "full yearly rent"),
    ("cap rate far too high", "already"), ("$1 placeholder price", "too low to be real")])
def test_the_reason_names_what_is_in_the_way(name, words, resolver, make_store):
    best = _solve(_record(resolver, **ROUTES[name]), resolver, PropertyScorer(make_store()))["best"]
    assert words in " ".join(best["reasons"])


def test_no_rate_target_is_below_what_lenders_offer(resolver, make_store):
    scorer = PropertyScorer(make_store())
    rec = _record(resolver, asking_price=300_000)
    solver = TargetSolver(scorer, rec, record_to_prop, CommercialPropertyAnalyzer, resolver)
    lowest = min(v for goal in ("green", "perfect") for k, v in solver.solve()[goal].items() if k == "rate")
    assert solver._rate_low and lowest >= solver._rate_low


@pytest.mark.parametrize("ptype", ["Multi-Family", "Mixed-Use", "Industrial", "Retail",
                                   "Retail-Office", "Office", "Hotel"])
def test_every_type_can_reach_100_on_its_own_loan_terms(ptype, resolver, make_store):
    """The limit above which a cap rate loses points must leave room for full marks. At a flat
    10% an office (35% down) could not get there without a loan nobody offers."""
    scorer = PropertyScorer(make_store())
    rent = "residential_rent" if ptype == "Multi-Family" else "commercial_rent"
    goals = _solve(_record(resolver, **{"property_type": ptype, "commercial_rent": 0,
                                        "residential_rent": 0, rent: 40_000, **({} if ptype == "Multi-Family" else COMMERCIAL),
                                        f"{rent}_user_entered": True}), resolver, scorer)
    assert {"price", "rent"} <= set(goals["perfect"])


def test_already_green_gets_only_the_100_target(resolver, make_store):
    scorer = PropertyScorer(make_store())
    rec = _record(resolver, asking_price=235_000)
    assert GREEN_SCORE <= scorer.score_property(rec)["score"] < PERFECT_SCORE
    assert _solve(rec, resolver, scorer)["green"] == {}


def test_page_carries_both_goals_and_the_reason(resolver, make_store):
    scorer = PropertyScorer(make_store())
    rec = _record(resolver, **ROUTES["construction"])
    goals = _solve(rec, resolver, scorer)
    row = build_report_row(rec, scorer.score_property(rec), goals)
    assert (row["green_targets"], row["best_possible"]) == (goals["green"], goals["best"])
    html = PropertyReportGenerator().render([row])
    assert "What would make this green (75+)?" in html and "Why isn't one change enough for 100?" in html
    assert f"s >= {GREEN_SCORE:.0f}) return ['excellent'" in html      # same line as the grade
