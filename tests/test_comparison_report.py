"""Tests for the deals the shortlist comparison offers: only active, scored ones, with the
price per square foot worked out, best score first."""

from reporting.report_views import comparison_deals


def _row(**kw):
    base = dict(address="1 St", city="Testville", type="Office", status="active",
                score=70, asking=1_000_000, sqft=10_000, cap_rate=7.0, coc=8.0,
                irr=12.0, em=1.8, dscr=1.3, cf_annual=20_000, dom=60,
                price_drop=0, verified_income_pct=0.0)
    base.update(kw)
    return base


def test_only_active_scored_deals_are_offered():
    rows = [
        _row(address="Active Scored"),
        _row(address="Inactive", status="inactive"),
        _row(address="Unscored", score=None),
    ]
    deals = comparison_deals(rows)
    addrs = {d["address"] for d in deals}
    assert addrs == {"Active Scored"}


def test_price_per_sqft_is_derived():
    deals = comparison_deals(
        [_row(asking=1_000_000, sqft=10_000)])
    assert deals[0]["price_psf"] == 100.0


def test_price_per_sqft_none_without_sqft():
    deals = comparison_deals([_row(sqft=0)])
    assert deals[0]["price_psf"] is None


def test_deals_sorted_best_score_first():
    rows = [_row(address="Low", score=55), _row(address="High", score=95)]
    deals = comparison_deals(rows)
    assert [d["address"] for d in deals] == ["High", "Low"]
