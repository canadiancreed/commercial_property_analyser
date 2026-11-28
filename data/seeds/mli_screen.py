"""Shipped defaults for the CMHC MLI cash-cap screen (config doc ``mli_screen``).

Every assumed input the screen uses lives here and is editable in the DB `config`
table; the screen lists each one it relied on in its output. Hand-maintained (unlike
the generated config_defaults.py).

Sources (checked 2026-11-25):
  * MLI Select page — point thresholds for existing properties (50/70/100 pts at
    40/60/80% of units at 30% of median renter income), min DCR 1.10 for standard
    rental housing, 10-year affordability commitment:
    https://www.cmhc-schl.gc.ca/professionals/project-funding-and-mortgage-financing/mortgage-loan-insurance/multi-unit-insurance/mliselect
  * "CMHC Multi-unit Fees and Premiums" at-a-glance PDF (doc 66798, 2025-05-13) —
    standard rental housing premiums ("All Other Loan Purposes" column = existing
    purchase / refinance), 0.25% per 5-yr amortization beyond 25 years, Select
    discounts 10/20/30% at 50/70/100 pts, application fee $150/unit:
    https://assets.cmhc-schl.gc.ca/sites/cmhc/professional/project-funding-and-mortgage-financing/mortgage-loan-insurance/multi-unit-insurance/mliselect/mli-select-multi-unit-fees-and-premiums-at-a-glance-en.pdf
"""

MLI_SCREEN = {
    "_comment": (
        "CMHC MLI cash-cap screen for EXISTING 5+ unit rentals (analysis/mli_screen.py). "
        "Every value here is an assumption the screen flags in its output. Tier terms, "
        "premiums and the affordability rule come from CMHC (see _sources); the cash cap, "
        "net worth, rate, cap rate and expense allowances are house assumptions."),
    "_sources": {
        "tiers": "https://www.cmhc-schl.gc.ca/professionals/project-funding-and-mortgage-financing/mortgage-loan-insurance/multi-unit-insurance/mliselect",
        "premiums": "CMHC Multi-unit Fees and Premiums at-a-glance (66798, 2025-05-13)",
        "verified_date": "2026-11-25",
    },
    "min_units": 5,
    "min_valid_asking_price": 1000,         # below this the ad's price is a placeholder ($1 = "call")
    # ── A) affordability ────────────────────────────────────────────────
    "affordable_rent_income_share": 0.30,   # rent <= median renter income x 0.30 / 12
    "affordability_tiers": [                # share of units affordable -> points (best first)
        {"min_share": 0.80, "points": 100},
        {"min_share": 0.60, "points": 70},
        {"min_share": 0.40, "points": 50},
    ],
    "tier_terms": {                         # existing properties
        "100":      {"max_ltv": 0.95, "amort_years": 50},
        "70":       {"max_ltv": 0.95, "amort_years": 45},
        "50":       {"max_ltv": 0.85, "amort_years": 40},
        "standard": {"max_ltv": 0.85, "amort_years": 40},
    },
    "affordability_commitment_years": 10,
    # ── B) normalized NOI ───────────────────────────────────────────────
    "vacancy_rate": 0.03,                   # of gross income
    "management_pct_egi": 0.05,             # added when the ad lists no management cost
    "replacement_reserve_per_unit": 500,    # $/unit/yr, added when the ad lists none
    "repairs_maintenance_per_unit": 1000,   # $/unit/yr, added when the ad lists none
    "expense_ratio_if_none_stated": 0.40,   # of EGI when the ad states no expenses
    # ── C) loan limits ──────────────────────────────────────────────────
    "lending_cap_rate": {"default": 0.07, "by_market": {}},   # by_market: {"kingston|ON": 0.065}
    "min_dcr": 1.10,
    "underwriting_rate": 0.0475,
    "compounding": "semi-annual",
    "borrower_net_worth": 500000,
    "net_worth_min_share_of_loan": 0.25,    # loan <= net worth / 0.25 (= 4x)
    "premium": {
        # (LTV upper bound inclusive, premium % of loan) — standard rental housing,
        # "All Other Loan Purposes" (existing purchase/refinance). >90% is Select only.
        "schedule": [[0.65, 0.0260], [0.70, 0.0285], [0.75, 0.0335], [0.80, 0.0435],
                     [0.85, 0.0535], [0.90, 0.0590], [1.00, 0.0615]],
        "amortization_surcharge_per_5yr": 0.0025,   # per 5-yr period beyond the base
        "amortization_surcharge_base_years": 25,
        "select_discount_by_points": {"50": 0.10, "70": 0.20, "100": 0.30},
        "effective": "2025-05-13",
    },
    # ── D) cash ─────────────────────────────────────────────────────────
    "closing_cost_pct": 0.035,              # LTT, legal, appraisal, environmental, BCA, CMHC app fee
    "cash_cap": 100000,
}
