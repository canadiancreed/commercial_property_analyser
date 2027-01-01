# Commercial Property Analyser v6.4.0

A terminal-based tool for evaluating Canadian commercial real estate investments. It calculates key performance metrics (Cap Rate, NOI, DSCR, IRR, Cash-on-Cash, Equity Multiple, and more), scores properties against configurable thresholds, ranks cities by investment opportunity, and generates HTML reports — all from a single interactive menu backed by a local SQLite database.

---

## Quick Start

```bash
# 1. Install dependencies (Python 3.11+)
pip install -r requirements.txt

# 2. Run the application
python main.py
```

### Developer tasks

A task runner wraps the common commands so you don't retype them:

- **Git Bash / Unix:** `make run` · `make web` · `make build` · `make test`
  (needs `make`: `winget install GnuWin32.Make`, or override the interpreter with
  `make build PY=py`).
- **Windows PowerShell (no install):** `.\make.ps1 build` · `.\make.ps1 run` ·
  `.\make.ps1 test` — same targets, uses the `py` launcher.

`build` compiles the desktop `.exe` straight to the **project root** (PyInstaller;
`CommercialPropertyAnalyser.exe`, the file you launch), with its scratch kept in the system
temp; `web` serves the UI at `http://localhost:8080`. The `.exe` is **not** tracked in git,
so after pulling new code you must rebuild it to see the new version.

`make test` runs the suite (1452 tests). See [`docs/test-coverage-v4.md`](docs/test-coverage-v4.md)
for a per-release map of every v4 feature to the test(s) that cover it.

No internet connection required. **As of v5.0.0 the local SQLite database (`properties.db`)
is the single source of truth for ALL data** — properties, rent rates, every config/reference
dataset (underwriting, screener, financing, scoring weights, industrial coefficients, vacancy
rates, the geographic crosswalk), per-city demographics/distances, and runtime state. No `.json`
file is read or written at runtime; the shipped defaults live as data-as-code in `data/seeds/`
and populate the DB on first run (`DataStore.ensure_seeded`). Bringing in property records is
still a separate, explicit action (the dormant `properties.json` legacy importer aside).

---

## Directory Structure

```
commercial_property_analyser_v2/
├── main.py                    # Entry point
├── utils.py                   # Shared address helpers
├── conftest.py                # pytest sys.path setup
├── pytest.ini                 # Test runner config + coverage flags
├── .coveragerc                # Coverage source/omit/threshold rules
├── requirements.txt           # numpy-financial (runtime), pytest, pytest-cov
│
├── models/                    # Plain data containers (no logic)
│   ├── property_input.py      # PropertyInput, UnitMix dataclasses
│   └── report_row.py          # ReportRow (metric / value / grade)
│
├── data/                      # Persistence layer (SQLite — the single source of truth)
│   ├── store.py               # DataStore + rent loaders; config/app_data/city tables; seeding
│   └── seeds/                 # Embedded shipped defaults (data-as-code) → seed the DB on first run
│                              #   (underwriting, screener, financing, score weights, industrial,
│                              #    vacancy, crosswalk, rate seeds, demographics, distances)
│
├── analysis/                  # Core financial analysis engine
│   ├── analyzer.py            # CommercialPropertyAnalyzer — orchestrates all metric groups
│   ├── mortgage.py            # MortgageCalculator (type-agnostic), DaysOnMarketCalculator
│   ├── financing_config.py    # get_financing/resolve_financing — per-type resolution + all routing
│   ├── deal_financing.py      # DealFinancing — loan ceilings, binding constraint, MLI panel, per-door
│   ├── rent_resolver.py       # RentResolver — derives annual rent; tags each line [A] advertised / [M] market
│   ├── underwriting_config.py # load_underwriting_config() — loader/validator for config/underwriting.json
│   ├── screener_config.py     # load_screener_config() — loader/validator for config/screener_config.json
│   ├── expense_ratio_config.py # resolve() — the expense ratio for a listing, from the `expense_ratios` config document
│   ├── vacancy_resolver.py    # resolve_vacancy() — region-keyed vacancy, 4-tier fallback chain (3.7)
│   └── metrics/               # Individual metric calculators
│       ├── income.py          # NOI, Cap Rate, Gross/Effective Rent, GRM, Cap Rate Risk Check,
│       │                      #   IncomeConfidenceMetrics (verified vs. estimated income, confidence multiplier)
│       ├── cash_flow.py       # Annual Cash Flow, CoCR, DSCR, Stress Test, fixed/variable Break-Even Occupancy
│       ├── returns.py         # IRR, Equity Multiple, CELOC
│       ├── financing_robustness.py # Rate/amort break-even margins, break-even diagnostic, scored robustness factor
│       ├── pricing.py         # Price/sqft, Price Drop %, Loan-to-Value
│       ├── property_types.py  # HotelMetrics (RevPAR, ADR, GOP), IndustrialMetrics
│       └── grader.py          # Converts numeric values to GOOD / FAIR / POOR grades
│
├── scoring/                   # Investment scoring and city ranking
│   ├── scorer.py              # PropertyScorer — 0-100 weighted score per property
│   └── city_ranker.py         # CityRanker — aggregates scores into city opportunity rankings
│
├── reporting/                 # Output generation
│   ├── printer.py             # ReportPrinter — terminal output (list, analysis view)
│   ├── property_report.py     # PropertyReportGenerator — HTML property investment report
│   ├── property_detail.py     # One property's detailed report as plain data (drawn by the desktop app)
│   ├── report_views.py        # What each portfolio report shows, as plain data (drawn by the desktop app)
│   ├── city_report.py         # CityReportGenerator — HTML city opportunity report
│   ├── price_check_report.py  # PriceCheckReportGenerator — realtor.ca price sweep results
│   ├── deal_watchlist_report.py   # DealWatchlistReportGenerator — scored deals over a threshold
│   ├── negotiation_report.py  # NegotiationReportGenerator — bid anchors for active deals
│   ├── vacancy_report.py      # VacancyReportGenerator — cash flow at 100/85/75/60% occupancy
│   ├── price_drop_report.py   # PriceDropReportGenerator — listings cut below original list
│   ├── benchmark_report.py    # BenchmarkReportGenerator — $/sqft & cap rate vs peer comps
│   └── regulation_report.py   # RegulationReportGenerator — rules triggered by door count
│
├── ui/                        # Interactive terminal menu (excluded from coverage)
│   ├── menu.py                # PropertyMenu — main loop, CRUD, analysis view, helpers
│   ├── rate_editor.py         # RateEditorMixin — commercial & residential rate editing
│   ├── config_editor.py       # ConfigEditorMixin — scoring weights, distances, demographics
│   └── csv_handler.py         # CsvHandlerMixin — CSV import and template export
│
├── scripts/                   # Scripted, re-runnable data fetches (refresh = re-run, writes the DB)
│   ├── fetch_interest_rates.py       # Updates the DB 'interest_rates' cache from the Bank of Canada
│   ├── fetch_geographic_crosswalk.py # Updates the DB 'geographic_crosswalk' config from StatCan
│   └── fetch_vacancy_rates.py        # Updates the DB 'vacancy_rates' config from CMHC RMS
│
│   (v5.0.0: all data lives in the SQLite DB — properties, rents, config/reference docs,
│    per-city demographics/distances, and runtime state. No json/ or config/ directories.)
│
└── tests/                     # Unit and integration tests (99%+ branch coverage)
    ├── test_models.py
    ├── test_utils.py
    ├── test_analysis_analyzer.py
    ├── test_analysis_mortgage.py
    ├── test_analysis_rent_resolver.py
    ├── test_metrics_income.py
    ├── test_metrics_cash_flow.py
    ├── test_metrics_returns.py
    ├── test_metrics_pricing.py
    ├── test_consistency_invariants.py
    ├── test_metrics_property_types.py
    ├── test_metrics_grader.py
    ├── test_data_store.py
    ├── test_scoring_scorer.py
    ├── test_scoring_scorer_extended.py
    ├── test_scoring_city_ranker.py
    ├── test_reporting_printer.py
    ├── test_reporting_generators.py
    ├── test_deal_watchlist_report.py
    ├── test_negotiation_report.py
    ├── test_vacancy_report.py
    ├── test_price_drop_report.py
    ├── test_benchmark_report.py
    └── test_regulation_report.py
```

---

## File Reference

### Root

| File | Purpose |
|---|---|
| `main.py` | Bootstraps `DataStore`, `RentResolver`, and `PropertyMenu`, then starts the menu loop. Sets the working directory to the project root so all relative JSON paths resolve correctly. |
| `utils.py` | `_display_address` formats an address for display; `_parse_address_sort` extracts street name and number for alphabetic property list sorting. |
| `conftest.py` | Adds the project root to `sys.path` so absolute imports work correctly during `pytest` runs. |
| `pytest.ini` | Configures test discovery, coverage sources, branch coverage, and XML/terminal report output. Coverage flags are in `addopts` so VS Code's Coverage Gutters extension picks up `coverage.xml` automatically on every test run. |
| `.coveragerc` | Excludes `main.py`, `ui/`, and `tests/` from coverage measurement. Enforces a 90% minimum. |
| `requirements.txt` | `numpy-financial` (runtime — used by `returns.py` for IRR via `numpy_financial.irr`, which pulls in `numpy`), plus `pytest` and `pytest-cov` for tests. Otherwise the application uses only the Python standard library. |

---

### `config/`

| File | Purpose |
|---|---|
| `underwriting.json` | House underwriting assumptions, loaded by `analysis/underwriting_config.py`: `noi_growth_default` (flat annual NOI growth applied to every property unless a property has a manual `noi_growth_rate` override), `exit_cap_spread_bps` / `exit_cap_aging_bps_per_year` (feed `ExitCapEstimator`), and `inflation_rate` (bands the NOI Growth Assumption grade). Missing file/keys raise `UnderwritingConfigError` rather than falling back to a hardcoded literal — change a value here and every property's returns move on the next analysis, no code edit required. |
| `financing.json` | Global financing assumptions, loaded by `analysis/financing_config.py`. **Two layers:** `defaults` (the four house-wide scalars — `down_payment_pct`, `interest_rate`, `term_years`, `hold_years` — edited via main menu `f`) plus an optional `property_types` map that refines down payment (`max_ltv`), rate (`rate_low`/`rate_high` midpoint), amortization (`amort_years`), DSCR floor, and fixed-expense fraction **per asset class** (office, retail, industrial, mixed-use, hotel, multi_family_1_4, multi_family_5plus, and the `retail_office → office` alias). `hold_years` is house-wide only. CMHC MLI-eligible classes — 5+ unit multifamily, and mixed-use meeting the 30% non-residential rule — rank on **MLI Standard** at an **85% acquisition-LTV cap** and carry an **MLI Select** upside sub-scenario; a `cmhc` block holds the verified MLI constants (`acquisition_ltv_cap`, `unverified_max_ltv`, `mli_standard`, `mli_select` with `amort_by_points` / `modeled_amort_years`). A uniform small-balance floor routes any deal whose 75%-LTV loan is below `min_practical_loan` (~$1M) to conventional. Missing `defaults` keys are a hard error; a missing/empty `property_types` map reproduces pre-per-type behavior exactly. |
| `screener_config.json` | Deal-screener thresholds, loaded by `analysis/screener_config.py` (hard-fail on missing key): `beo_display_cap` / `beo_warning_threshold` (break-even occupancy cap + warning), `motivated_price_drop_pct` / `motivated_max_dom_days` / `low_monthly_bleed_threshold` (the price-drop-velocity Deal Context read), and the **mixed-use component engine** knobs — `component_vacancy` (residential/commercial vacancy, mixed-use only), `mixed_use_commercial_gross_expense_ratio`, and `commercial_majority_threshold`. |
| `expense_ratios` (DB config document; shipped defaults in `data/seeds/expense_ratios.py`) | Operating-expense ratios as a fraction of EGI, loaded by `analysis/expense_ratio_config.py`: `by_type` (office / retail / industrial / retail-office / multi-family / residential / hotel), `nnn` (commercial listings tagged NNN **that have their own rent**, taken as net — one priced at the gross city average keeps its type ratio; never Multi-Family or Residential), `untyped` (no type chosen yet), and `ranges` (the [low, high] bounds behind the "Low / High for this type" warning). Edited in the desktop app under Settings → Expense ratios; saving re-analyses every listing. No ratio is written in the Python. |

---

### `models/`

Plain dataclasses with no business logic or I/O.

| File | Key Classes |
|---|---|
| `property_input.py` | `PropertyInput` — all user-supplied fields for a property (address, price, rates, unit mix, hotel/industrial details). `UnitMix` — residential unit breakdown by bedroom count and floor count. |
| `report_row.py` | `ReportRow(metric, value, grade)` — one row in a printed or saved analysis report. |

---

### `data/`

| File | Purpose |
|---|---|
| `store.py` | **`DataStore`** — reads and writes all JSON files under `json/`. Manages property CRUD (`load_properties`, `save_property`, `update_property`, `delete_property`), commercial and residential rent persistence, city tracking, and the missing-rent registry. **`CommercialRentLoader`** / **`ResidentialRentLoader`** — thin adapters that wrap `DataStore` for dependency injection into `RentResolver`. |

---

### `config/`

| File | Purpose |
|---|---|
| `underwriting.json` | House underwriting assumptions, loaded and validated by `analysis/underwriting_config.py` (missing file/keys are a hard error, not a silent fallback). Every tunable risk constant lives here — nothing is hardcoded in the Python: `noi_growth_default`, `exit_cap_spread_bps`, `exit_cap_aging_bps_per_year`, `inflation_rate`, `stress_rate_bump` / `stress_min_dscr` (rate-shock stress test), `confidence_uncertainty_start` / `confidence_steepness` / `confidence_floor` (data-confidence multiplier shape), `cap_rate_risk_threshold_pct` / `cap_rate_risk_slope` / `cap_rate_risk_max_haircut` (graduated high-cap-rate haircut), `dom_normal_days` / `dom_stale_days` / `drop_modest_pct` / `drop_large_pct` / `drop_severe_pct` (DOM/Price Drop bands), `market_signal_verified_income_threshold_pct` / `dom_stale_confidence_factor` / `price_drop_confidence_factor` / `joint_signal_confidence_factor` / `thin_market_confidence_factor` / `market_signal_confidence_floor` / `amplifier_engage_min_signals` / `low_income_conf_always_engages_amplifier` (market-signal confidence amplifier), `liquidity_distance_reference_km` / `liquidity_population_reference` / `liquidity_weight_distance` / `liquidity_weight_population` / `liquidity_weight_growth` / `liquidity_liquid_threshold` / `liquidity_thin_threshold` (market-liquidity proxy). |

---

### `analysis/`

| File | Purpose |
|---|---|
| `analyzer.py` | **`CommercialPropertyAnalyzer`** — the central analysis orchestrator. Takes a `PropertyInput` and a `RentResolver`, resolves rent, constructs all metric groups (including the additive `DealFinancing` rows), and exposes `report()` (list of `ReportRow`) and `to_record()` (dict ready for `DataStore`). `_resolve_noi_growth` picks a property's manual `noi_growth_rate` override if set, else the flat `noi_growth_default` house assumption from `config/underwriting.json` — no per-city rate; `json/city_demographics.json` population growth is not used here (only by `scoring/`). |
| `mortgage.py` | **`MortgageCalculator`** — monthly payment, annual payment, down payment, loan balance, and outstanding principal at end of hold period. Compounding is province-aware: every Canadian jurisdiction (all 10 provinces + 3 territories, matched by 2-letter code **or** spelled-out name, e.g. "Ontario"/"Québec") uses semi-annual compounding per the Interest Act s. 6; anything else falls back to monthly. **`DaysOnMarketCalculator`** — days between the listing date and today. This module is deliberately **type-agnostic** — it receives resolved scalars and never learns property types exist. |
| `financing_config.py` | Loads/validates `config/financing.json` (two-layer). **`get_financing(property_type, units, loan_estimate)`** / **`resolve_financing(price, …)`** merge the resolved per-type block over `defaults` and derive the four scalars the pipeline consumes. **All financing routing lives here and nowhere else:** the `retail_office → office` alias, the multi-family 1-4/5+ split by unit count, CMHC MLI eligibility (5+ residential units, or mixed-use with commercial GFA ≤30% — computed as `mixed_use_commercial_gfa_share` = 1/floors under the equal-plate convention), the **uniform small-balance carve-out** (75%-LTV loan below `min_practical_loan` → conventional, for any MLI-eligible type), and the MLI **Standard** (ranking, 85% LTV / 40yr / DSCR 1.20) + **Select** (upside, 85% cap / point-tier amortization / DSCR 1.10) scenario pair returned as `select`. Every listing is an existing-building acquisition, so LTV is capped at 85% for both programs — 95% is unmodelled, labelled upside. `load_financing_config()` still returns the `defaults` block (backward-compatible); `save_financing_config()` (menu `f`) rewrites `defaults` while preserving the `property_types` map. |
| `deal_financing.py` | **`DealFinancing`** — the additive per-type financing rows, sitting alongside `MortgageCalculator`: LTV- and DSCR-constrained loan ceilings, which one binds (`Binding Constraint`), per-door economics (`Units`, `Price / Door`, `Avg Rent / Door`), and the CMHC / MLI panel (rendered only for MLI-routed deals — 5+ multifamily or eligible mixed-use). `loan_from_payment()` inverts the semi-annual payment formula to size the DSCR-constrained loan at the qualifying rate (`contract + stress_test_bump`). |
| `rent_resolver.py` | **`RentResolver`** — determines effective annual rent in priority order: explicit `annual_rent` on the property → market commercial rates × sqft → market residential rates × unit mix. Every rent-detail line is tagged `[A]` (advertised/in-place from the listing) or `[M]` (market-rate placeholder); `[M]` dollars count as *estimated* in the Income verified/estimated split. Logs cities with missing market data to `DataStore` for follow-up. |
| `underwriting_config.py` | Loads and caches `config/underwriting.json`. Hard-fails (`UnderwritingConfigError`) if the file or a required key (`noi_growth_default`, `exit_cap_spread_bps`, `inflation_rate`) is missing, rather than silently falling back to a hardcoded default. |
| `screener_config.py` | Loads and caches `config/screener_config.json`. Hard-fails (`ScreenerConfigError`) on a missing file/key — same philosophy as the other config loaders. |
| `expense_ratio_config.py` | Loads, validates and saves the `expense_ratios` document (`ExpenseRatioConfigError` on a missing key or a value that is not a 0–1 fraction). **`resolve(property_type, lease_type, override, own_rent)`** returns the ratio and its source in this order: per-listing override → NNN ratio (commercial, and only with the listing's own rent) → type ratio → `untyped`. `PropertyInput.expense_ratio_applied` / `.expense_ratio_source` call it on demand; `PropertyInput.expense_ratio` itself is the override only (normally `None`). `applied_for_record(record)` gives reports the ratio a stored record was analysed at. |

#### `analysis/metrics/`

Each module exposes a class whose `rows()` method returns a list of `ReportRow` objects included in the final report.

| File | Metrics Produced |
|---|---|
| `income.py` | Gross Rent, Effective Gross Income, Estimated Expenses, NOI, Entry Cap Rate, Estimated Exit NOI, GRM, Cap Rate Risk Check (flags cap rates well above the regional norm), Income Verification / Confidence Multiplier (data-confidence axis — verified vs. imputed income share). **`MixedUseComponents`** — the mixed-use-only per-component income/expense engine: splits commercial vs. residential GPR, applies component vacancies and the lease-type-aware commercial expense ratio while the residential component always uses the residential default (Ontario RTA — a net/NNN tag can only describe the commercial lease), and rolls up to blended EGI / opex / NOI plus the `Commercial Share of GPR`, commercial-majority warning, and `Commercial Lease Expiry` card rows. |
| `cash_flow.py` | Annual Cash Flow, Cash-on-Cash Return (CoCR), Cash Invested, DSCR, Stress Test (DSCR re-priced at `interest_rate + stress_rate_bump`, graded PASS/FAIL against `stress_min_dscr`), Break-Even NOI / NOI %, and **Break-Even Occupancy** — a fixed/variable expense split using the property type's `fixed_expense_fraction`: `BEO = (ADS + f·opex) / (GPR · (1 − ((1−f)·opex / EGI)))`, capped at 100% with a `⚠` marker above the `beo_warning_threshold`. |
| `deal_financing.py` (in `analysis/`) | Max LTV, LTV Max Loan, DSCR Max Loan (@ qualifying rate), Max Supportable Loan, Binding Constraint (`LTV` / `DSCR` / `n/a (GDS/TDS)`), and Refi Headroom (when LTV binds); for multifamily: Units, Price / Door, Avg Rent / Door. The **CMHC / MLI panel renders only when the deal is actually MLI-routed** (Standard 85% LTV / 40yr; Select 85% acquisition cap with point-tier amortization modelled at 45yr; the 95%-LTV-is-unverified-upside note) — no MLI rows appear on any conventional deal (small-balance, 1–4 unit, or non-eligible mixed-use). |
| `returns.py` | IRR (`numpy_financial.irr`), Equity Multiple, CELOC Speed Score and Seller Bleed (informational listing-economics rows — not inputs to the property score), Market Staleness (DOM). Hold period is house-wide (default **25 years**). |
| `financing_robustness.py` | **`FinancingRobustness`** — rate and amortization break-even margins to two thresholds (covenant breach and cash-flow zero) reported as two separate readings plus their spread, a break-even-financing diagnostic ("positive at X% / Yyr"), a pass/conditional/fails-all verdict, and a scored **0–100 Financing Robustness** sub-score (rate margin weighted 0.7, amortization 0.3; refs in `config/underwriting.json`). Covenant is the per-type `covenant_dscr` from `config/financing.json`. |
| `pricing.py` | Price/Sq Ft (labeled with its scope — e.g. "Ground Floor" when the mixed-use commercial component is priced separately from the whole building), Original Price, Price Drop %, Loan-to-Value |
| `property_types.py` | **Hotel**: Rooms, ADR, Occupancy %, RevPAR, CPOR, Annual Revenue, GOP grade. **Industrial**: Warehouse/office/yard sqft, dock & drive-in door counts, clear height, blended rate, estimated annual rent. |
| `grader.py` | `grade(metric, value)` — maps a numeric value to `"GOOD"`, `"FAIR"`, `"POOR"`, or `""` using per-metric thresholds. |

**Data integrity — no silent fallbacks.** The metrics never emit a plausible-looking
number in place of a broken one. Mandatory inputs fail loudly: a missing/zero square
footage or a zero exit cap rate raises `ValueError` (callers already route these to a
partial "no analysis" record rather than crashing). Where a zero is a legitimate edge
rather than bad data, the row is flagged instead of faked: GRM shows `N/A (no rent)` for
a property in a city with no rent data yet; DSCR and the stress test show `N/A (no debt)`
for an all-cash deal; CoCR, Equity Multiple, and CELOC show `N/A (no cash invested)`.
`tests/test_consistency_invariants.py` drives a matrix of Canadian configurations through
the real analyzer and asserts the metric groups stay internally consistent (e.g. annual
debt service == monthly payment × 12, `exit_price × exit_cap == terminal NOI`), and locks
the Canadian semi-annual compounding convention against a regression to US monthly.

**Independent risk axes.** Risk is deliberately kept on separate signals rather
than collapsed into one opaque number:
- **Structural/debt risk** — DSCR, Break-Even NOI/Occupancy, and the rate-shock **Stress Test**
  (`cash_flow.py`): the mortgage payment re-priced at `interest_rate + stress_rate_bump` (default
  +2 percentage points, config-driven), graded PASS/FAIL against `stress_min_dscr`.
- **Data confidence** — `IncomeConfidenceMetrics` (`income.py`): how much of a property's income
  is advertised/in-place versus a market-rate estimate. Every rent line is tagged `[A]`
  (advertised) or `[M]` (market placeholder) in `rent_resolver.py`; the **verified/estimated split**
  counts all `[M]` dollars as estimated — a `$/sqft` or city-average unit rent no longer displays as
  "100% verified". A narrower subset (imputed lines from the "Unknown" unit-type bucket) additionally
  carries the coefficient of variation of the *same* city rent sample used to build the average — no
  invented risk premium — and feeds a small, bounded `confidence_multiplier` onto the overall
  property score only; DSCR/cap rate/NOI/IRR are never touched.
- **Pricing/cap-rate signal** — the **Cap Rate Risk Check** row (`income.py`): a cap rate above
  the limit for its type (`cap_rate_risk_threshold_by_type`, 11-14.5%) is flagged as a market
  signal of illiquidity/vacancy/value-erosion risk rather than read as pure upside. It's a soft
  flag — it does not fail the deal — and feeds the same bounded confidence multiplier via a
  graduated (not cliff) haircut: 0 at/below the threshold, growing linearly at
  `cap_rate_risk_slope` per point above it, capped at `cap_rate_risk_max_haircut` no matter how
  high the cap rate goes.
- **Market/listing signals** — DOM ("Market Staleness") and Price Drop % (`scoring/scorer.py`)
  carry no fixed sign: a long time-on-market or big price cut can mean opportunity (motivated
  seller) or warning (something's wrong), depending on the rest of the deal. Both are weighted
  **zero** in the raw score (`json/score_weights.json`) — they never move the score on their own.
  Instead they **amplify** the existing confidence haircut above, but only when there's genuine
  low confidence: income confidence (`is_high_income_conf`) is INCOME-only — verified income vs.
  `market_signal_verified_income_threshold_pct` — and does not look at cap rate, since cap-rate
  risk already gets its own direct haircut above and would otherwise be double-counted. The
  amplifier engages when income confidence is low, or when at least
  `amplifier_engage_min_signals` independent risk signals stack up together (e.g. a flagged cap
  rate *and* a thin market) — a lone cap-rate flag on an otherwise clean, verified deal does not
  open it. A clean, liquid, fully-verified deal with a stale, discounted listing scores exactly
  as it would without those signals; a low-confidence or thin-market deal with the same signals
  gets a deeper, floor-bounded haircut.
  Always surfaced as a neutral **Deal Context** panel (DOM/drop/liquidity bands, income
  verification %, and a factual — never a buy/pass — "Read" line) in the property report modal, so
  a human makes the final opportunity-vs-warning call. The "Read" also carries a **price-drop-velocity**
  trigger (`config/screener_config.json`): a fast cut (≥ `motivated_price_drop_pct` off at ≤
  `motivated_max_dom_days`, regardless of staleness) fires a motivated-seller read, and the monthly
  seller bleed distinguishes *circumstantial* motivation (carrying cost below
  `low_monthly_bleed_threshold` — estate/retirement/relocation) from *financial pressure*. It fires
  independently of, and alongside, the existing staleness read.

Most thresholds/weights/shapes for these axes live in `config/underwriting.json`; the
price-drop-velocity and break-even-occupancy thresholds live in `config/screener_config.json`.

---

### `scoring/`

| File | Purpose |
|---|---|
| `scorer.py` | **`PropertyScorer`** — produces a 0–100 investment score from a saved property record. Weights the scored components (Cap Rate, CoCR, IRR, Equity Multiple, **Financing Robustness**, Location); **DSCR, Cash Flow, Price Drop and DOM ship at zero weight** — DSCR and Cash Flow are display-only (de-collinearized from CoCR, their weight moved to Financing Robustness), and Price Drop / DOM amplify the confidence multiplier instead (see "Market/listing signals" above). Cash Flow is scored as **% of asking price**, CoCR/Cash-Flow ramps extend below zero to preserve rank order past break-even. A stored record with no `financing_robustness` value reads as **pending** — the factor is dropped and the rest renormalize — never a silent 0. After all adjustments a **covenant cap** clamps the final score to ≤ `covenant_score_cap` (default 60) when current DSCR is below the per-type covenant. CMHC MLI-eligible records also carry a **dual score** — ranked on MLI Standard, with an MLI Select upside score + gap alongside. Weights and floor/ceiling thresholds are configurable and persisted in `json/score_weights.json`. Also provides `solve_goals()`. |
| `target_solver.py` | **`TargetSolver`** — the single change (asking price, rent, interest rate or down payment) that would lift a listing to a green score (75) or to 100, each re-scored before it is shown; when no single change reaches 100, the combination that does and why one is not enough. |
| `city_ranker.py` | **`CityRanker`** — groups scored properties by city and computes per-city signals (avg score, best score, volume, cap rate, price drop, DOM, CoCR). Metric factors are **normalized per listing, then averaged** (not averaged then normalized — the ramp's clamp is non-linear, so the order matters), applies configurable city-level signal weights, and reports how many active listings are still awaiting re-analysis (`pending_reanalysis`). |

---

### `reporting/`

| File | Purpose |
|---|---|
| `printer.py` | **`ReportPrinter`** — terminal-only output. `print_report(analyzer)` prints a formatted metric table to stdout. `list_properties(store)` prints a numbered property list sorted by city then street name/number. |
| `property_detail.py` | The lines, colours and targets of one property's detailed report, as plain data. The desktop app draws it with its own components (**Detailed report** on the edit screen), so it follows the app's look and dark mode. |
| `report_views.py` | The columns, filters, colours and rows of the desktop app's 13 portfolio reports, as plain data. `poc_nicegui/report_ui.py` draws them with the app's own components. Rows come from the same builders as the HTML pages the terminal menu opens. |
| `property_report.py` | **`PropertyReportGenerator`** — renders a self-contained HTML file with a sortable, filterable table of all properties. Each row shows the investment score, per-component breakdown, financial metrics, and the target asking price / rent / interest rate / down payment that would achieve a near-perfect score. The modal for each property includes a neutral **Deal Context** panel (DOM/price-drop/liquidity bands, income verification %, and a factual "Read" line). Opens in the default browser. |
| `city_report.py` | **`CityReportGenerator`** — renders a self-contained HTML city opportunity report ranked by opportunity score (geometric mean of deal quality × market depth). Shows volume, avg/best scores, key financial signals, inactive-listing comparables, and demographic data where available. The per-city "Score contributions" breakdown is the actual factor contribution emitted by `CityRanker` (no recomputation), so it always matches the configured weights. Opens in the default browser. |
| `price_check_report.py` | **`PriceCheckReportGenerator`** — renders the results of a realtor.ca price sweep: each stored property classified as price dropped / risen / unchanged / not found / not checked, with the stored vs found price and delta. |
| `deal_watchlist_report.py` | **`DealWatchlistReportGenerator`** — an interactive table of **active**, scored deals. Embeds the deals as JSON and renders client-side: every column is click-to-sort and the list filters live by minimum score, cap rate, and price drop. Surfaces cap rate, cash-on-cash, IRR, annual cash flow, DSCR, days-on-market and price drop. |
| `negotiation_report.py` | **`NegotiationReportGenerator`** — for each active, scored property, the single lever value (price / rent / interest rate / down payment) that would alone lift the deal to a perfect score, with the gap from today's asking. Uses the scorer's `solve_goals`. Interactive: click-to-sort columns and live filters for minimum score, cap rate, and negotiation room. |
| `vacancy_report.py` | **`VacancyReportGenerator`** — stress-tests each income property by recomputing cap rate and annual cash flow at 100 / 85 / 75 / 60% occupancy, holding debt service constant. Debt service comes from the province-aware `MortgageCalculator`. Interactive: click-to-sort columns and filters for minimum score and "stays cash-flow positive at a chosen occupancy". |
| `price_drop_report.py` | **`PriceDropReportGenerator`** — listings whose current asking has fallen below their original list price. Interactive: click-to-sort columns (default largest drop first) and filters for minimum drop % and status. |
| `benchmark_report.py` | **`BenchmarkReportGenerator`** — compares each property's $/sqft and cap rate against the average of comparable listings, preferring the tightest comp set available (city+type → province+type → type-wide) and excluding the property from its own average. Flags each as underpriced / at market / overpriced. Interactive: click-to-sort columns and filters for verdict and minimum comp count. |
| `regulation_report.py` | **`RegulationReportGenerator`** — tags each property with the Canadian rules its unit (door) count puts it under (commercial lending, CMHC MLI, GST/HST rental rebate, building code Part 3, Ontario multi-res tax class / Bill 23 / RentSafeTO, Quebec 6+ dwellings, NL 4+ units). Rules are data (`RULES`: threshold, jurisdiction, confidence, source link); classification is server-side (`classify`), where each rule exists is `_rule_applies_in`. Built straight from stored records — no scoring. Interactive: filters for status, province, rule and door range; door-count band table by province. |

---

### `ui/`

The interactive terminal menu. Excluded from test coverage — all logic that can be unit-tested lives in the layers below. `PropertyMenu` inherits from three mixins so each file stays under 1 000 lines.

| File | Purpose |
|---|---|
| `menu.py` | **`PropertyMenu`** — main menu loop (`run()`), property CRUD actions (`_add`, `_edit`, `_delete`, `_view`, `_list`), HTML report launchers (`_open_report`, `_open_city_report`, `_open_watchlist_report`, `_open_negotiation_report`, `_open_vacancy_report`, `_open_price_drop_report`, `_open_benchmark_report`, `_open_mli_screen` — the CMHC MLI cash-cap screen, see `docs/mli-screen.md`), the realtor.ca price check (`_price_check`), bulk re-analysis (`_reanalyze_all`, `_reanalyze_city`), and core helpers (`_prompt_property`, `_record_to_prop`, `_sorted_props`, `_pick_index`). |
| `rate_editor.py` | **`RateEditorMixin`** — menu options 7 & 8. Edit or add commercial rent rates ($/sqft/yr, split by property type) and residential rent rates ($/mo, split by bedroom count) per city. Automatically re-analyses all properties in that city after saving. |
| `config_editor.py` | **`ConfigEditorMixin`** — menu option `s`. Edit per-component scoring weights and floor/ceiling thresholds. Sub-options let you manage city distances to regional centres (used by the Location scoring component) and city demographic data (population, annual growth). |
| `csv_handler.py` | **`CsvHandlerMixin`** — menu option 9. Imports properties from a CSV file (auto-detects encoding, handles files with or without a header row). Also exports a blank template CSV so users know the expected column order. |

---

### `json/`

All files are created automatically on first use. They are plain UTF-8 JSON and can be edited manually if needed.

| File | Schema Summary |
|---|---|
| `properties.json` | Array of property records. Each record is the output of `CommercialPropertyAnalyzer.to_record()` — all input fields plus a `results` array of `{metric, value, grade}` objects. |
| `commercial_rents.json` | `{ "cities": { "Ottawa": { "province": "ON", "types": { "Office": 22.5, "Retail": 28.0 } } } }` |
| `residential_rents.json` | `{ "cities": { "Ottawa": { "province": "ON", "units": { "bachelor": 1400, "one_br": 1700, "two_br": 2100 } } } }` |
| `score_weights.json` | Scoring weights (active, non-zero weights are renormalized to sum to 1.0 — DSCR, Cash Flow, Price Drop and DOM ship at zero, see "Market/listing signals" and the scorer notes above), floor/ceiling thresholds per metric (Cash Flow is scored as % of price and its ramp extends below zero), `cap_rate_thresholds` (the Cap Rate floor/ceiling **per property type**), city-level signal weights, the confidence smoothing constant `k`, and `covenant_score_cap` (the below-covenant score ceiling, default 60). |
| `city_distances.json` | `{ "Cobourg": { "nearest_centre": "Toronto", "distance_km": 100 } }` |
| `city_demographics.json` | `{ "cobourg": { "population": 20000, "population_2016": 19000, "growth_pct_annual": 1.02, "source": "Stats Canada 2021 Census" } }` — census population growth, used by `scoring/city_ranker.py` for city opportunity depth and by `scoring/scorer.py` (with `city_distances.json`) as one input to the market-liquidity proxy that gates the DOM/Price-Drop confidence amplifier. Not used as a rent/NOI growth assumption (see `config/underwriting.json`). |
| `missing_rent_data.json` | Tracks which cities are missing commercial or residential rent data so the menu can prompt the user to fill them in. |
| `vacancy_rates.json` | CMHC Rental Market Survey apartment (residential) vacancy keyed by StatCan CMA/CA code, plus provincial + national aggregates. Consumed by `analysis/vacancy_resolver.py` as tiers 1-3 of the vacancy chain. A scripted download (`scripts/fetch_vacancy_rates.py`), not hand-edited. CMHC's HMIP portal blocks programmatic access, so the fetch pulls the identical CMHC series republished by StatCan's WDS (tables 34-10-0127/128/129). |
| `geographic_crosswalk.json` | StatCan Geographic Attribute File (92-151-X): every CSD (municipality) → its CMA/CA and province as numeric codes, plus a normalized name index for the city-name → CSD-code hop. Powers tiers 2-3 of the vacancy chain. A scripted download (`scripts/fetch_geographic_crosswalk.py`), versioned by census. |
| `interest_rates.json` | The **sourced base rate** for mortgage pricing: the Government of Canada 5-year benchmark bond yield, fetched from the Bank of Canada Valet API. A scripted download (`scripts/fetch_interest_rates.py`; shared logic in `analysis/rate_feed.py`), also auto-refreshed by the desktop app on boot. `config/financing.json` prices every per-type rate as `this base + an asset-class credit spread`; the resolver shifts the stored bands by `(fetched yield − the authored anchor)`. |
| `reanalyze_errors.log` | Plain-text log written by **Re-analyze all** (`r`) when a property fails to analyze: a timestamp header plus the full traceback for each failed record (address · MLS · type). Overwritten each run; deleted automatically when a run completes with no errors. Not JSON — a debugging aid so an error count is never a dead end. |

**Regional vacancy pipeline (3.7).** Vacancy is resolved per region by
`analysis/vacancy_resolver.py` through an always-terminating 4-tier fallback chain —
surveyed region → parent CMA/CA → provincial average → per-type constant floor — each
figure carrying a source stamp (and a reliability flag where the source provides one). The
`vacancy_rates.json` and `geographic_crosswalk.json` files above are **scripted, versioned
downloads**: refresh by re-running `scripts/fetch_geographic_crosswalk.py` (StatCan, per
census) and `scripts/fetch_vacancy_rates.py` (CMHC RMS via StatCan's WDS, annually), then
re-analyze (`r`). No hand-entry — "data will change" is handled by re-running. The
committed files hold a real October-2025 fetch (140 surveyed regions across 11 provinces).
CMHC figures are shown with the required "Adapted from Canada Mortgage and Housing
Corporation, Rental Market Survey, &lt;reference date&gt;" attribution wherever they surface.

**Interest-rate base feed (4.8).** Mortgage rates are priced off a single sourced number —
the Government of Canada 5-year benchmark bond yield from the **Bank of Canada Valet API** —
not hand-typed guesses. `analysis/rate_feed.py` fetches it (offline-safe: a failed fetch
keeps the last good `json/interest_rates.json`, and the engine ultimately falls back to the
`rate_base` anchor in `config/financing.json`); `scripts/fetch_interest_rates.py` is the CLI,
and the desktop app auto-refreshes once/day on boot plus a manual **Refresh base rate**
button in Settings. Each per-type rate is `base + an asset-class credit spread`: only the
base is sourced; the spreads remain documented lender-credit estimates. Re-analyze (`r`)
after a refresh to apply new rates. Bank of Canada data carries the attribution "Source:
Bank of Canada" and is not an endorsement.

**Settings config in the database (4.9).** The editable Settings config — financing
(`config/financing.json`) and scoring + city-opportunity config (`json/score_weights.json`) —
is stored in the SQLite `config` table (`DataStore.read_config`/`write_config`), one JSON
document per name. The JSON files stay as the **shipped defaults**: a missing row seeds from
its file once, then the DB is the live source. Every per-asset-class lending rule (spread/
LTV/amortization/DSCR), the CMHC sub-blocks, and the base-rate anchor are editable on the
**Settings** tab, with an advanced raw-JSON editor for the complete financing document.
Re-analyze (`r`) to apply changes.

---

## Menu Reference

```
  1  List all properties
  2  View analysis for a property
  3  Add a new property
  u  Add a property from a realtor.ca URL
  4  Edit a property
  5  Delete a property
  6  Open investment report in browser
  c  Open city opportunity report
  w  Open deal watchlist
  n  Open negotiation targets
  v  Open vacancy sensitivity
  d  Open price drop alerts
  b  Open cap-rate & $/sqft benchmarking
  g  Open regulation thresholds (by door count)
  p  Check realtor.ca prices (all properties)
  7  Edit commercial rent rates
  8  Edit residential rent rates
  9  Import properties from CSV
  r  Re-analyze all properties
  s  Scoring formula & weights
  f  Global financing defaults (down payment / rate / amortization / hold)
  0  Exit
```

### Key Workflows

**Adding your first property (option 3)**
Enter the address (must include city and province, e.g. `123 Main St, Ottawa ON`), listing price, MLS number, property type, square footage, unit mix if residential, and the per-property numbers (taxes, construction cost, lease type). Down payment %, interest rate, and amortisation term resolve **automatically from the financing config by property type** (and unit count, for the multi-family 1-4/5+ split); hold period is house-wide. None of them are asked or shown here — they're not per-listing fields. Expense ratio is likewise resolved automatically from the property type and lease — from the `expense_ratios` settings document (desktop app → Settings → Expense ratios), **re-read every time the listing is analysed**. It is never stored on the listing, so changing a percentage in Settings moves every listing of that type; the only per-listing value is an optional override typed into the desktop form's Expense ratio field, which is kept and labelled `(override)`.

**Database upgrades are backed up automatically.** When a new version needs to migrate the database, it first writes a complete copy beside it — `db/properties.backup-schema-v<N>-<date>-<time>.db`, where `<N>` is the schema version the copy preserves — and refuses to upgrade if that copy cannot be written. To undo an upgrade, close the app and rename the backup to `properties.db`. Backups are kept until you delete them. The analyser resolves rent from market data if available; otherwise it saves the property with partial results and prompts you to add rates via option 7 or 8.

**Global financing defaults (option `f`)**
Down payment %, interest rate, amortisation (loan term), and hold period live in `config/financing.json`. That file has **two layers**: a `defaults` block (the four house-wide scalars — what option `f` edits) and an optional `property_types` map that refines down payment / rate / amortization / DSCR floor / fixed-expense fraction **per asset class** (the same reasoning that keeps expense ratio per-type — one office-and-hotel-and-multifamily number would be wrong). At analysis time the tool resolves the per-type block, merges it over `defaults`, and derives each property's scalars; `hold_years` is always house-wide. All routing lives in `analysis/financing_config.py`: the `retail_office → office` alias, the multi-family 1-4/5+ split, CMHC MLI eligibility (5+ multifamily, and mixed-use meeting the 30% rule — commercial share = 1/floors), the uniform small-balance floor (sub-$1M-loan deals of any type → conventional), and the MLI Standard (85% LTV, the ranking basis) / MLI Select (upside, shown alongside with the gap) scenario pair. Option `f` edits the `defaults` layer only and offers to re-analyse all properties so the change flows into every mortgage, cash-flow, and return figure; the `property_types` blocks are edited in the JSON directly (per-type menu editing is out of scope for now). **Expense ratio is not one of these** — it's set *by property type and lease* (`models/constants.py`, e.g. NNN ≈ 8%, hotel ≈ 63%, multi-family ≈ 45%). To change either a property's financing or its expense ratio, change its type/lease; you can't (and don't need to) set them per listing.

**Re-analyzing all properties (option `r`)**
Re-runs the full analysis over every saved property — the propagation path for a config change (financing type blocks, underwriting assumptions, screener thresholds). It reports `updated / skipped / errors`: *skipped* means the city has no market rent rates yet (add them via 7/8), and *errors* are genuine failures. When any error occurs, each failed property is listed on the console (address · MLS · type · exception) and full tracebacks are written to `json/reanalyze_errors.log`; a clean run deletes that log.

**Adding rent data (options 7 / 8)**
Enter commercial rates in $/sqft/year, broken down by type (Office, Retail, Industrial, Mixed-Use). Enter residential rates in $/month by bedroom count (Bachelor through 4BR). After saving, every property in that city is automatically re-analysed with the new data.

**Importing from CSV (option 9)**
Type `template` at the path prompt to save a pre-filled example CSV. Populate it and re-import. Rows missing an address, MLS number, original price, or square footage are skipped with a logged error; all others are saved even if a full analysis cannot be run.

**Scoring & weights (option `s`)**
Adjust the weight (0–100%) of each of the nine **property** scoring components and set the floor (score = 0) and ceiling (score = 10) values. Cap Rate has one weight and a floor/ceiling per property type. Weights are normalised automatically, so disabling a component (set weight to 0) redistributes its share across the rest. Sub-options `d` and `m` manage city distances and demographic data.

A separate sub-editor tunes the **city opportunity** formula. A city must be good on **both** axes — profitable deals *and* enough of them — so the score is the weighted **geometric mean** of quality and depth: `opportunity = 100 · quality^quality_exp · depth^depth_exp`. Because it's multiplicative, neither axis can carry the other: a huge market full of weak deals scores low, and a single great listing scores low.

- **Quality** (0–1) is the renormalised weighted blend of deal/market metrics (independent of city size), feeding the report's "Deal-quality contributions" breakdown:
  - *Active listings* (still for sale): cap rate, cash-on-cash, IRR, DSCR, annual cash flow, price drop from original list, days on market.
  - *Inactive listings* (off-market, treated as transacted for demand signals): cap rate, absorption (inactive share = demand signal), price trend (active asking vs inactive = appreciation signal).
  - *Cross / structural*: active-vs-inactive cap-rate trend and the single best deal score.
  - *Demographics* (where available): population (log-scaled) and annual population growth.
- **Depth** (0–1) grows log-scaled with active listing count (`opportunity_depth_ref`, the count earning ~full depth, default 50). Its weight is `opportunity_depth_exp` (default 0.4; quality gets the rest).
- **Outlier screen**: active listings whose estimated rent implies an implausible cap rate (`outlier_max_cap_rate`, default 12%) or cash-on-cash (`outlier_max_coc`, default 25%) are kept in the inventory count but dropped from the income averages, so a bad estimate can't inflate a city.

The displayed score is the **honest raw value** (geometric mean, realistic top ~60) — not rescaled, so a weak field of markets reads as mostly Fair/Weak rather than being flattered (grades: Excellent ≥75, Good ≥55, Fair ≥35). The browser price-range filter keeps a city if **any** of its active listings fall in the range (not just the city average). `confidence_k` now only drives the displayed "Data Confidence" indicator; it no longer scales the score. All knobs live in `json/score_weights.json`.

**HTML reports (options 6 / c)**
Option 6 opens a property report in your browser — sortable by any column, showing score breakdowns and the target adjustments needed to reach a near-perfect score. Option `c` opens a city opportunity ranking (geometric mean of deal quality and market depth), with an accurate per-factor quality breakdown and inactive-listing comparables. The price-range filter shows a city only if it has active listings in range, and the shown count/avg price reflect that in-range subset.

**Focused reports (options w / n / v / d / b)**
Each opens a single-purpose HTML report in the browser, built from the same scored property set. All five are interactive: **click any column header to sort** (click again to reverse), plus the report-specific filters noted below.

- **`w` Deal Watchlist** — active, scored deals with the key return metrics. Filters: minimum score (starts at 55), cap rate, and price drop.
- **`n` Negotiation Targets** — for each active, scored deal, the one lever (price / rent / rate / down payment) that alone would make it a perfect score, plus the gap from today's asking. Filters: minimum score, cap rate, and negotiation room.
- **`v` Vacancy Sensitivity** — cap rate and annual cash flow for every income property at 100 / 85 / 75 / 60% occupancy, with debt service held constant, to show how much vacancy each deal can absorb. Filters: minimum score, and "stays cash-flow positive at a chosen occupancy".
- **`d` Price Drop Alerts** — listings now priced below their original list price, largest cut first. Filters: minimum drop % and status.
- **`b` Cap-Rate & $/sqft Benchmarking** — every property's price-per-sqft and cap rate against the average of comparable listings (city+type, then province+type, then type-wide), flagged underpriced / at market / overpriced. Filters: verdict and minimum comp count.

**Regulation thresholds (option `g`)**
Which properties fall under which rules, by unit (door) count — e.g. commercial mortgage at 5+, CMHC MLI, the GST/HST rental rebate unit test at 4+, Ontario's multi-residential tax class at 7+, RentSafeTO at 10+ units and 3+ storeys in Toronto, Quebec's 6+ dwelling tax rate. Each rule shows its threshold, a confidence level and a source link; click a rule to filter to it. The two rules that change financing (5+ units, CMHC MLI) also show each property's score and the score it would have without the rule — computed by re-analysing with `financing_config.rules_disabled(...)` (`analysis/rule_impact.py`); the same appears in the Investment Report popup. Also a door-count band table by province. A screening aid, not legal advice — thresholds researched Nov 2026; update `RULES` in `reporting/regulation_report.py` when they change.

**Add from a realtor.ca URL (desktop app: Add / Edit Property; terminal: option `u`)**
Paste a listing URL and the page is read by the **`realtor_extractor` module** (v6.0.0) — a separate local package, installed with `pip install -e D:\Code\realtor_dor_ca_page_data_extractor`. `scraping/listing_reader.py` maps its output onto the app's fields: street, city, province, price, MLS number, taxes, floor area (5,000 sq ft assumed when none is posted), storeys and listing date. Property type and unit mix are taken from the listing where it states them — a commercial listing that also describes dwelling units is read as Mixed-Use, whatever realtor.ca's own "Property Type" says — and the record is then analysed on import; otherwise it is saved incomplete for completion via Edit. Rents or NOI the listing states are reported in the record's notes but not applied. The listing link is stored on the record (`listing_url`). The module opens a Chrome (or Edge) window; if realtor.ca blocks it, the desktop dialog accepts the page source pasted from your own browser instead.

**Price check (option p)**
Looks each stored property up on realtor.ca and reports which prices have dropped, risen, or been delisted since you saved them. A record with a stored listing link is opened directly; otherwise the address is web-searched (in Firefox) to find the listing. Either way the listing page itself is read by the `realtor_extractor` module. Progress is checkpointed so a long sweep can be resumed.

---

## Supported Property Types

| Type | Rent Resolution |
|---|---|
| Office, Retail, Mixed-Use, Retail-Office | Commercial rate ($/sqft/yr) × net leasable sqft |
| Industrial | Blended rate across warehouse, office component, and yard sqft |
| Residential, Multi-Family | Residential rate ($/mo) × unit mix by bedroom count × 12 |
| Hotel | ADR × Occupancy % × Rooms × 365, or manual annual revenue |

---

## Running Tests

```bash
# Full suite with branch coverage (generates coverage.xml for VS Code)
python -m pytest

# Quick run without coverage output
python -m pytest --no-cov

# Show only failures with short tracebacks
python -m pytest --tb=short -q
```

Coverage is enforced at 90% minimum by `.coveragerc`. The current suite achieves **99%+ branch coverage** across all non-UI modules.

---

## Metrics Glossary

| Metric | Description |
|---|---|
| **Cap Rate** | NOI ÷ (Asking Price + Construction Cost). Core yield metric — higher is better. |
| **Construction financing** | Construction is **financed into the mortgage, never paid in cash** (loan-to-cost). The down payment and the loan are both sized on total project cost (asking + construction), so cash invested is the down payment only, debt service carries the build, and "Loan to Value" is loan ÷ total project cost. The Mortgage section shows **Total Project Cost**. With no construction this is the ordinary purchase case. |
| **Construction-viability haircut** | A listing that needs construction is not a fully viable income business as it stands, so its score is multiplied by `1 − min(construction_penalty_max_haircut, construction_penalty_weight × construction ÷ (asking + construction))` — at the shipped weight of 1.0, discounted by exactly construction's share of the project (cap 75%). Both settings are in the `underwriting` document. No construction, no haircut. |
| **NOI** | Net Operating Income — Effective Gross Income minus estimated operating expenses. |
| **DSCR** | Debt Service Coverage Ratio — NOI ÷ Annual Mortgage Payment. Values below 1.0 mean the property cannot service its debt from income alone. |
| **CoCR** | Cash-on-Cash Return — Annual Cash Flow ÷ Cash Invested. Measures immediate income yield on equity deployed. |
| **IRR** | Internal Rate of Return — annualised return over the hold period, computed by `numpy_financial.irr` on the period cash-flow array (equity out at year 0, operating cash flow each year, plus **net** sale proceeds at exit), so it reflects cash-flow timing. Independent of the Equity Multiple, not back-derived from it. When the stream has no real IRR root (e.g. an underwater exit) the report reads "IRR not meaningful" rather than a substitute number. |
| **Equity Multiple** | Total positive cash returned ÷ Cash Invested, from the same cash-flow array (sale proceeds are **net** of the loan payoff). A value of 2.0× means you doubled your money over the hold period. |
| **NOI Growth Assumption** | The flat annual NOI escalation used to project the cash-flow array and terminal (exit) NOI. Defaults to `noi_growth_default` in `config/underwriting.json` for every property; a property with a manual `noi_growth_rate` override uses that instead. Not derived from city population growth. |
| **GRM** | Gross Rent Multiplier — Asking Price ÷ Annual Gross Rent. Lower is better. |
| **CELOC Speed Score** | (Est. NOI ÷ Cash Invested) × 100. Graded FAST CELOC / CELOC POSSIBLE / LENDER FRICTION / NO CELOC. Informational listing economics — not an input to the property score. |
| **Seller Bleed** | Estimated cumulative carrying cost the seller has absorbed while the listing sat on market: `((Est. Expenses + Annual Mortgage) ÷ 12) × (Days on Market ÷ 30) × Vacancy Rate`. Informational — not an input to the property score. |
| **RevPAR** | Revenue Per Available Room — ADR × Occupancy Rate. Hotel-specific. |
| **CPOR** | Cost Per Occupied Room — Total Operating Cost ÷ Occupied Room-nights. Hotel-specific. |
| **Price Drop** | (Original Price − Asking Price) ÷ Original Price. Carries no fixed sign — weighted zero in the raw score. A large/severe cut (config: `drop_large_pct` / `drop_severe_pct`) instead amplifies the confidence multiplier, but only when the deal isn't already high-confidence and liquid — see "Market/listing signals" above and the Deal Context panel. |
| **DOM** | Days on Market — from listing date to today. Carries no fixed sign — weighted zero in the raw score. A stale listing (config: `dom_stale_days`) instead amplifies the confidence multiplier under the same condition as Price Drop above. |
| **Stress Test** | DSCR recomputed with the mortgage re-priced at `interest_rate + stress_rate_bump` (config, default +2 pp). PASS/FAIL against `stress_min_dscr` (config, default 1.20). A structural/debt-risk check — independent of the confidence rows below. |
| **Break-Even Occupancy** | The occupancy at which income exactly covers fixed costs plus debt service, using a fixed/variable expense split: `(ADS + f·opex) ÷ (GPR · (1 − ((1−f)·opex ÷ EGI)))`, where `f` is the property type's `fixed_expense_fraction`. Displayed value is capped at 100% and carries a `⚠` marker above `beo_warning_threshold` (config, default 0.85). |
| **Binding Constraint** | Which ceiling limits the loan: `LTV` (price × `max_ltv`) or `DSCR` (the largest loan whose stressed debt service at the qualifying rate — `contract + stress_test_bump` — holds DSCR at `dscr_floor`). Shows `n/a (GDS/TDS)` for 1-4 unit residential, which qualifies on borrower income rather than a DSCR floor. |
| **Max Supportable Loan** | `min(LTV-constrained loan, DSCR-constrained loan)` — the largest loan the property can actually carry, and the figure the Binding Constraint names. |
| **Refi Headroom** | Shown only when **LTV** binds: `DSCR Max Loan − Max Supportable Loan` — the additional debt the property's income could support at the current NOI before hitting the DSCR floor. Omitted when DSCR binds or there's no DSCR floor. |
| **Financing Robustness** | A scored 0–100 factor and card panel measuring how much financing stress a deal absorbs. **Rate Risk** (scheduled/certain — the term matures and renews at market) and **Amortization Risk** (conditional — only on a forced refinance) are reported as two separate readings, each to two thresholds: **covenant breach** (DSCR falls to the per-type covenant) and **cash-flow zero** (DSCR 1.00). The gap between them is itself the signal — covenant breach usually arrives first, while cash flow is still positive (the lender acts before the owner feels pain). Threshold-independent: "+180 bps" is an absolute fact, comparable across asset classes. The sub-score weights rate margin more heavily (0.7/0.3); refs live in `config/underwriting.json`. Takes the scoring weight vacated by the now-display-only DSCR and Cash Flow. |
| **Break-Even Financing** | The financing terms a deal needs to reach positive cash flow and DSCR ≥ its per-type covenant (e.g. "DSCR≥1.25 up to 7.71% · cash-flow-positive up to 10.54% at 25yr"), plus a verdict: passes at current terms / conditional / **fails under all realistic terms**. Diagnostic only — not a score input. |
| **Covenant score cap** | A post-hoc gate: when a property's current (unstressed) DSCR is below its per-type `covenant_dscr`, its final score is capped at `covenant_score_cap` (config, default 60) — covenant compliance is a gate, not a factor that strong projected returns can outweigh. Applied after all other adjustments; floors nothing; skipped when DSCR is unavailable (no-debt / pending) so a missing value never triggers a false cap. Not a return to weighted DSCR scoring. |
| **Mixed-use component engine** | For `mixed_use` only, income/expenses are computed per component rather than building-wide: commercial EGI/opex use `component_vacancy.commercial` and a lease-type-aware commercial ratio (NNN with the listing's own commercial rent → `expense_ratios.nnn`, otherwise → `mixed_use_commercial_gross_expense_ratio`); residential EGI/opex use `component_vacancy.residential` and **always** `expense_ratios.by_type.residential` (Ontario RTA — a net/NNN tag can only describe the commercial lease). The card's Vacancy Rate and Expense Ratio then show the blended effective values. Prevents an NNN tag from overstating NOI building-wide. A per-listing expense override replaces both component ratios. |
| **Commercial Share of GPR** | Commercial GPR ÷ total GPR (mixed-use). Above `commercial_majority_threshold` (config, default 0.50) the card warns that lenders may classify and price the deal as commercial, not mixed-use — informational only; it does not change financing routing. |
| **Commercial Lease Expiry** | Mixed-use passthrough field — the commercial tenant's lease end date if present in the listing, else "unknown ⚠" (an unknown single-tenant term is itself a binary-vacancy signal). Never fetched externally. |
| **Price / Door · Avg Rent / Door** | Multi-family per-unit economics: Price ÷ Units, and monthly GPR ÷ Units. |
| **CMHC MLI panel** | Rendered only when the deal is MLI-routed — 5+ residential units, or mixed-use with commercial GFA ≤30% (share = 1/floors, equal-plate convention). Shows **MLI Standard** (85% LTV / 40yr / DSCR 1.20 — the ranking basis) and **MLI Select** (85% acquisition cap / point-tier amortization modelled at 45yr / DSCR 1.10 — upside). 95% LTV is labelled *unverified upside* (requires 100pts + DSCR≥1.20 + full lender advance). No MLI rows appear on conventional deals. |
| **MLI dual score** | MLI-eligible deals are ranked on the **MLI Standard** score and carry an **MLI Select** upside score + the gap. Because acquisition LTV is capped at 85% for both programs, equity/loan are identical, so the Select edge is amortization (45 vs 40yr) and the 1.10 DSCR floor — not leverage — and the gap is small by construction. Shown on the card as "MLI Select N (+gap)". |
| **Small-balance floor** | Uniform across all MLI-routed types: a deal whose **75%-LTV loan** (`price × 0.75`, not price) is below `min_practical_loan` (~$1M) finances conventionally (75% LTV / 25yr), not MLI — an MLI lender declines a sub-floor balance regardless of asset type. No deal of any type gets MLI terms on a sub-$1M loan. |
| **Mixed-use 30% rule** | A mixed-use building is CMHC MLI-eligible only when commercial gross floor area ≤30% **and** it has ≥5 residential units. Commercial share is `1 ÷ floor_count` under the equal-plate convention (ground-floor commercial, upper floors residential), gated flat at 30% — 4+ floors (≤25%) qualify, 3 floors (33.3%) do not. |
| **Income Verification** | % of a property's income that is advertised/in-place from the listing (`[A]`, "verified") vs. a market-rate estimate (`[M]`, "estimated"). A `$/sqft` or city-average unit rent is `[M]` and counts as estimated. Informational — does not alter DSCR, NOI, cap rate, or IRR. |
| **Confidence Multiplier** | A small, bounded multiplier (config-shaped, floor `confidence_floor`) applied to the **overall property score only**, driven by measured income uncertainty (coefficient of variation of the same rent sample used for imputed lines) and, if flagged, the high-cap-rate signal below. 1.0× = fully verified income. |
| **Cap Rate Risk Check** | Flags when Cap Rate exceeds the limit for its type (`cap_rate_risk_threshold_by_type`, 11-14.5%; `cap_rate_risk_threshold_pct` for any other) — a market signal of illiquidity/vacancy/value-erosion risk that a high cap rate alone doesn't otherwise surface. Soft flag; does not fail the deal. |
| **Market Signal Multiplier** | The DOM/Price-Drop confidence amplifier described above (config: `dom_stale_confidence_factor` / `price_drop_confidence_factor` / `joint_signal_confidence_factor` / `thin_market_confidence_factor`, floor `market_signal_confidence_floor`). 1.0× when the signals don't trigger, or when they do but the deal is already high-confidence and liquid. |
| **Market Liquidity** | A config-weighted thinness proxy (`liquidity_*` keys) from distance to the nearest major centre, city population and population growth — bands to liquid / moderate / thin. Growth counts both ways in steps (`liquidity_growth_steps`): decline makes a market thinner, 0–1% a year is neutral, faster growth makes it deeper. A city missing any of the three reads "no data". Never changes the score. The switch that decides whether a stale/discounted listing reads as opportunity or warning; never an independent score input. |
| **Deal Context** | The property-report panel that surfaces DOM/price-drop/liquidity bands, income verification %, and a neutral, factual "Read" line (never a buy/pass recommendation) — the human-facing view of the market-signal confidence axis. |
