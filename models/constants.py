# Sources:
#   Expense ratio defaults and ranges:
#     - BOMA International Experience Exchange Report (EER) 2023 — office, industrial
#     - REALPAC Annual Income & Expense Study 2023 — Canadian commercial benchmarks
#     - CBRE Canada Market Outlook 2023/2024 — retail, mixed-use, hotel
#     - CMHC Rental Market Report 2023 — multi-family residential
#     - STR / CoStar Hotel Operating Statistics 2023 — hotel OER benchmarks
#   NNN vs. gross lease split:
#     - NAIOP Research Foundation, "Net Lease Market Update" 2023
#   Vacancy rate defaults (Canadian markets):
#     - CBRE Canada Office Figures Q4 2025 — office ~14%
#       https://www.cbre.ca/insights/figures/canada-office-figures-q4-2025
#     - Colliers / JLL Canada Q1 2026 — industrial ~4–5%
#       https://www.jll.com/en-ca/insights/market-outlook/canada-real-estate
#     - CMHC 2025 Rental Market Report — multi-family/residential ~3%
#       https://www.cmhc-schl.gc.ca/media-newsroom/news-releases/2025/canadas-vacancy-rate-rises-amid-historically-high-rental-construction
#     - Mixed-use/retail-office blended (office + retail average): ~9%
#     - Hotel excluded: uses occupancy rate (RevPAR/ADR model), not vacancy

# Default vacancy rate by property type (Canadian market, 2025/Q1 2026).
# Hotel is 0.0 — it uses occupancy rate (RevPAR/ADR model), not vacancy.
# NNN leases share the underlying property-type vacancy; tenant absorbs the
# income impact via lease structure, but the asset still faces market vacancy.
VACANCY_RATE_DEFAULTS = {
    "office":        0.14,   # CBRE Canada Q4 2025: national avg ~13.6%
    "retail":        0.05,   # CBRE/Colliers Canada 2025: ~4–6%
    "industrial":    0.05,   # JLL/Colliers Canada Q1 2026: ~3.5–5.2%
    "mixed-use":     0.09,   # Blended office + retail average
    "retail-office": 0.09,   # Blended office + retail average
    "multi-family":  0.03,   # CMHC 2025 Rental Market Report: ~3.1%
    "residential":   0.03,   # CMHC 2025 Rental Market Report: ~3.1%
    "hotel":         0.00,   # Excluded — modelled via occupancy rate instead
}

# Ordered province/territory codes (alphabetical) — the source for the Province
# dropdown (10 provinces + 3 territories).
PROVINCE_CODES = (
    "AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT",
)
CANADIAN_PROVINCES = frozenset(PROVINCE_CODES)

# Spelled-out province/territory names → 2-letter code. realtor.ca addresses
# show the full name (e.g. "Ontario"); the rest of the app stores the short
# form, so imported addresses are normalised through this map.
PROVINCE_NAME_TO_CODE = {
    "alberta":                   "AB",
    "british columbia":          "BC",
    "manitoba":                  "MB",
    "new brunswick":             "NB",
    "newfoundland and labrador": "NL",
    "newfoundland":              "NL",
    "nova scotia":               "NS",
    "northwest territories":     "NT",
    "nunavut":                   "NU",
    "ontario":                   "ON",
    "prince edward island":      "PE",
    "quebec":                    "QC",
    "québec":                    "QC",
    "saskatchewan":              "SK",
    "yukon":                     "YT",
}

PROP_SHORTCUTS = {
    "o":  "Office",
    "r":  "Retail",
    "i":  "Industrial",
    "m":  "Mixed-Use",
    "re": "Residential",
    "mu": "Multi-Family",
    "h":  "Hotel",
    "ro": "Retail-Office",
}

PROPERTY_TYPES = set(PROP_SHORTCUTS.values())

# Commercial types that are resolved via $/sqft market rates.
# Residential and Multi-Family are excluded — they use unit-mix rent resolution.
COMMERCIAL_TYPES = {"Office", "Retail", "Industrial", "Mixed-Use", "Hotel", "Retail-Office"}
COMMERCIAL_TYPES_LOWER = {t.lower() for t in COMMERCIAL_TYPES}

# Operating-expense ratios are NOT constants (v5.11.0): they live in the `expense_ratios`
# config document (Settings -> Expense ratios; shipped defaults in
# data/seeds/expense_ratios.py) and are read through analysis/expense_ratio_config.py.
