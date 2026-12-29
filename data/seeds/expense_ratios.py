"""Shipped defaults for the operating-expense ratios (config doc ``expense_ratios``).

This file is the ONLY place the shipped percentages are written. At runtime they are
read from the DB `config` table (Settings -> Expense ratios) through
analysis/expense_ratio_config.py; nothing in the analysis code carries a ratio.
Hand-maintained (unlike the generated config_defaults.py).

A ratio is the share of Effective Gross Income spent on operating the building
(tax, insurance, maintenance, management, landlord-paid utilities):
NOI = EGI x (1 - ratio).
"""

EXPENSE_RATIOS = {
    "_comment": (
        "Operating-expense ratios, as a fraction of Effective Gross Income. Every listing "
        "uses the ratio for its property type, looked up each time it is analysed - change "
        "a value here and every listing of that type follows on the next analysis. "
        "'nnn' applies to a commercial listing tagged NNN that has its own rent, which is "
        "taken as net; a tagged listing priced at the city average (a gross rent) uses its "
        "type ratio. Never to Multi-Family or Residential: residential costs cannot be "
        "passed to tenants. 'untyped' applies to "
        "a listing saved before a type is chosen. Mixed-Use is computed per component: its "
        "residential part uses by_type.residential, its commercial part uses the screener "
        "document's mixed_use_commercial_gross_expense_ratio (or 'nnn' when tagged NNN with its own commercial rent). "
        "'ranges' are the [low, high] bounds outside which the report warns that a ratio "
        "is unusual for the type."
    ),
    "by_type": {
        "office":        0.46,
        "retail":        0.38,
        "industrial":    0.27,
        "retail-office": 0.42,
        "multi-family":  0.40,
        "residential":   0.40,
        "hotel":         0.65,
    },
    "nnn":     0.08,
    "untyped": 0.40,
    "ranges": {
        "office":        [0.32, 0.50],
        "retail":        [0.28, 0.48],
        "industrial":    [0.22, 0.42],
        "retail-office": [0.32, 0.50],
        "multi-family":  [0.38, 0.55],
        "residential":   [0.30, 0.50],
        "hotel":         [0.55, 0.72],
        "nnn":           [0.04, 0.15],
    },
    "sources": {
        "office":        "BOMA EER 2023: gross-lease office OER typically 38-45%",
        "retail":        "CBRE Canada 2023: gross-lease retail OER typically 35-42%",
        "industrial":    "BOMA EER 2023: industrial (gross lease) OER typically 28-38%",
        "retail-office": "REALPAC / CMHC 2023: retail-office blended OER typically 38-44%",
        "multi-family":  "CMHC Rental Market Report 2023: multi-family OER typically 40-50%",
        "residential":   "CMHC 2023: single-family residential rental OER typically 35-45%",
        "hotel":         "STR / CoStar 2023: full-service hotel OER typically 60-68%; limited-service 55-62%",
        "nnn":           "NAIOP 2023: NNN retail/office landlord expenses typically 5-12%",
    },
}
