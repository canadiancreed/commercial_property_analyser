# TODO — Verified & Re-Ranked Work List

> **Origin:** Derived from `version_two_TODO.md` (full review of 2026-06-10/11). Every item in
> that document was re-verified against the codebase on **2026-06-12**. Items confirmed fixed
> were dropped (see the table below); items confirmed still present were carried forward,
> re-ranked, and updated with current line references; new bugs found during this verification
> pass were added (Section N).
>
> **Baseline at verification:** 954 tests passing, 98.89% branch coverage, all of changelog
> versions 2.0.1 → 2.7.1 landed.
>
> **Re-verified 2026-12-03** against v5.9.0 (main is at v5.10.0; the difference is the CMHC
> MLI screen, which touches none of these items). 1,626 tests collected; 1,032 records in
> `db/properties.db`. Every item below carries a **Status 2026-12-03** line. The crash items
> (P1-4, P1-8, P1-9, P1-12, P1-14) were re-run, not just re-read.
>
> **Read this before using the item bodies:** they were written in June against the JSON-file
> codebase. File names and line numbers inside them are stale (`_record_to_prop` is now
> `analysis/report_builder.py::record_to_prop`; rates, config, demographics and distances are
> SQLite tables; most editing happens in `poc_nicegui/app.py`, not `ui/menu.py`). Trust the
> status line over the body.
>
> **New work found since June is in Section R at the end.** Decisions that are settled and must
> not be re-opened (what the tool is for, the by-design items, the 25-year hold, why the expense
> ratios already include tax) are in `docs/review-2026-11-decisions.md`, Part 1.
>
> **Ground rules (unchanged from the original):**
> - One existing test still asserts buggy behaviour (`tests/test_menu_listing_date.py`, see P1-5)
>   and must be rewritten alongside its fix.
> - Run `python -m pytest` after every change; coverage is enforced at 90% via `.coveragerc`.

---

## Items DROPPED — verified fixed (do not re-implement)

| Original item | Status | Where fixed |
|---|---|---|
| A1 (retail-office floor loss) | ✅ Fixed 2.0.1 | `_record_to_prop`, `to_record`, CSV, add form; suites `test_retail_office_floor_loss.py`, `test_floor_preservation_all_types.py` |
| A2 (zero-rate placeholders kill missing-rate workflow) | ✅ Fixed 2.1.0-b | Stubs now `None`; migration in `ensure_city_in_rates`; suite `test_zero_rate_stub_bug.py` |
| A3 (resolved NOI growth frozen as fake override) | ✅ Fixed 2.3.0 | `to_record()` saves `None` for auto-resolved growth; 463 records backfilled. **Note: the identical bug for `vacancy_rate` is NOT fixed — see P1-1** |
| A1-spinoff (saved rent freezes against market updates) | ✅ Fixed 2.1.0/2.2.0 | Two-key `commercial_rent_user_entered` / `residential_rent_user_entered` design; 19 records backfilled. **But see new bug N3** |
| B1 (CSV drops Hotel type) | ✅ Fixed 2.4.0 | `"hotel"` added to local set; `test_csv_hotel_import.py`. **The set still diverges from `models/constants.py` — see P2-1 (I2)** |
| B2 (stress test ~10× too lenient) | ✅ Fixed 2.5.0 | `DebtMetrics` reprices the payment at `rate + bump`; magnitude test added. **But see new bug N4 (all-cash edge)** |
| B3 (type edit doesn't reset vacancy) | ✅ Fixed 2.6.0 (immediate half only) | `vacancy_rate: None` on type edit. **The "proper" two-key half is NOT done — see P1-1** |
| B4 (optional-field edit crashes app) | ✅ Fixed 2.6.0 | try/except in the `optional` branch; `test_menu_optional_field_edit.py`. **Residue: commas still not stripped there — see N6** |
| B5 (`be_ratio` GOOD on zero/negative NOI) | ✅ Fixed 2.7.0 + 2.7.1 | `float('inf')` sentinel for `est_noi <= 0`, displays "N/A" |
| B6 (`_write` not crash-safe) | ✅ Fixed 2.7.0 + 2.7.1 | Atomic `.tmp` + `os.replace()` + `.bak` rollback copy |
| D3 (ensure_city_in_rates ↔ resolver integration test) | ✅ Covered | `test_zero_rate_stub_bug.py` (36 tests, includes end-to-end `_reanalyze_all`) |
| C2 (tests asserting bugs) | ✅ Mostly done | Stress-test and NOI-growth tests rewritten with their fixes. **One residual: `test_menu_listing_date.py` — folded into P1-5** |
| F3 (partial) | ✅ Partially done 1.6.1 | `utils.py` deleted; address helpers moved to `core/address.py`. **Consolidation of `parse_city_province`/`PROVINCES` is NOT done — see P2-3** |
| P1-1 (vacancy frozen as an override) | ✅ Fixed 3.7 / 4.7.2 | Regional vacancy resolver; stored value is a user override only; override field in the desktop form. *(verified 2026-12-03)* |
| P1-2 (Canadian compounding) | ✅ Fixed 2.x–3.x | Semi-annual compounding in `analysis/mortgage.py`, shared with the stress test. *(verified 2026-12-03)* |
| P1-10 (`_meta` treated as a city) | ✅ Moot since 5.0.0 | Demographics are table rows; no `_meta` key. *(verified 2026-12-03)* |
| Phase 4 / G (JSON → SQLite) | ✅ Done 4.0.0 + 5.0.0 | All data in `db/properties.db`. **Positional API, province-less rent keys and the two registries were not resolved by it — see P1-3, P2-9, R7** |
| P3-2 / C3 (tests read live data) | ✅ Done 5.0.0 | Temporary databases and `data/seeds`. *(verified 2026-12-03)* |
| H1 (sensitivity matrix) | ✅ Done, in a different form | Deal sensitivity report (rent × exit cap IRR grid) and Vacancy sensitivity report. Not the rate × vacancy DSCR grid originally specified. |
| H2 (price history) | ✅ Done | `price_history` and `status_history` on each record (`history_logic.py`); Price-drop report. |
| H5 (portfolio summary) | ✅ Done | Pipeline summary report (`reporting/pipeline_report.py`). |
| Config keys never reaching existing databases (found Nov 2026) | ✅ Fixed 5.7.2 | Schema v6 backfill. **Standing rule: adding a top-level key to a shipped default in `data/seeds` requires registering the backfill again at the next schema version**, or existing databases never get it. |

---

# EXECUTION ORDER

> **Scope decision (2026-06-12):** the CSV import path will be replaced by a new import tool
> once the SQLite migration (Phase 4) lands. All CSV-specific items (P1-6, P1-7, P2-5/F2,
> P3-5/D2, and the CSV halves of N2) are therefore **LOW priority** regardless of their
> original tags — fix only if trivially cheap or if they block something else.

Phases are ordered; items within a phase are ordered. Criticality tags:
**[CRITICAL]** silently corrupts stored data or core metrics · **[HIGH]** wrong results or
crash on realistic input · **[MED]** real defect, limited blast radius · **[LOW]** hygiene.

> **Re-ranking note vs. the original document:** the 2026-06-11 priority change that made the
> SQLite migration (Section G) the #1 item was motivated by the truncate-and-rewrite corruption
> window in `DataStore._write`. That window was closed by the 2.7.0/2.7.1 atomic-write + `.bak`
> fixes, so G's urgency reverts to its original assessment: a worthwhile structural migration,
> best done **after** the enums/raw-metrics refactors so the schema is designed around the
> corrected contract. It is now Phase 4.

---

## PHASE 1 — Remaining correctness bugs

### P1-1. [CRITICAL — latent: harmless until `VACANCY_RATE_DEFAULTS` is next updated; must land BEFORE any defaults refresh] Vacancy rate: resolved value persisted into the override field — the exact A3 ratchet, never fixed for vacancy

> **Status 2026-12-03 — DONE.** Vacancy now resolves on every analysis through `analysis/vacancy_resolver.py`; the stored `vacancy_rate` is a genuine user override only (`PropertyInput.__post_init__` no longer fills it), and the desktop form has the override field. Suites: `test_type_switch_vacancy_reset.py`, `test_vacancy_resolver.py`. Note: `main.py` still calls `migrate_vacancy_rate_to_null()` on every CLI start, which would wipe overrides set in the desktop app — see R9.

> **Status note (2026-06-12):** a scan of all 476 records confirmed every typed record
> currently carries its *correct* type-specific default (Office 14%, Mixed-Use 9%,
> Multi-Family 3%, etc.) — the dataset is healthy-but-frozen, so there is no active harm
> *today*. The bug fires the moment `models/constants.py::VACANCY_RATE_DEFAULTS` is updated
> to newer CMHC/CBRE figures: zero existing records would pick up the change, and new records
> would silently diverge from old ones. **Tripwire:** treat this fix as a hard prerequisite
> of any defaults refresh; consider adding a comment on the constant pointing here.

The A3 fix (changelog 2.3.0) repaired this pattern for `noi_growth_rate` only. Vacancy still
has it end-to-end:

- `analysis/analyzer.py:171` — `to_record()` writes `"vacancy_rate": p.vacancy_rate`, which is
  the **resolved** value (`PropertyInput.__post_init__` fills `None` from
  `VACANCY_RATE_DEFAULTS` by property type).
- `ui/menu.py:953` — `_record_to_prop` passes the stored value back as `vacancy_rate`, which
  `__post_init__` treats as explicit and skips re-resolution.

**Consequences:**
1. If the defaults in `models/constants.py` are ever updated (they cite dated market reports —
   "CBRE Canada Q4 2025" etc.), **no existing record ever picks up the new default**. Every
   one of the ~476 saved records carries its frozen vacancy forward forever.
2. The 2.6.0 type-edit reset only covers the menu edit path. Any other route that changes a
   record's type (CSV re-import, manual JSON edit) keeps the old type's vacancy.
3. True user-set vacancy is indistinguishable from a frozen resolved default in the stored
   data — same migration-ambiguity problem A3 had.

**Fix direction (mirror the A3 fix exactly):** reserve the stored `vacancy_rate` key strictly
for genuine user overrides (`None` otherwise); on each analysis re-resolve from the type
default. If display reproducibility matters, persist the resolved value under a separate key
(`vacancy_rate_resolved`) the same way. Note there is currently **no UI field that sets an
explicit vacancy override** (the add form doesn't prompt for it), so — exactly as with the A3
backfill — all stored values are resolver-derived and can be cleared to `null` in a one-time
data migration.

**Scope addition (2026-06-12): per-property vacancy override field.** Vacancy is currently
not visible or editable in either the add form (`_prompt_property` never prompts for it) or
the edit form (no entry in the 37-field table at `ui/menu.py:193-231`) — the only interaction
is the indirect type-change reset. A per-property vacancy override is a reasonable
underwriting feature (a specific building's actual vacancy often differs from the market
average), but it **must land together with the two-key fix above, not before it**: adding an
edit field while the stored key still conflates override-with-resolved would permanently
freeze every edited record and recreate the A3 bug for vacancy. Treat the editable field and
the override-vs-resolved separation as one unit of work.

**Tests:** round-trip test asserting that after `to_record` → `_record_to_prop` → re-analyze,
a changed `VACANCY_RATE_DEFAULTS` entry propagates; assert the edit-type reset still works;
assert a user-entered override survives re-analysis while non-overridden records re-resolve.

---

### P1-2. [HIGH] Canadian mortgage compounding convention not honoured (was B7d / H6)

> **Status 2026-12-03 — DONE.** `analysis/mortgage.py` `effective_monthly_rate` / `amortization_payment` (shared with the stress test in `DebtMetrics`); the report shows a Compounding row.

`analysis/mortgage.py:14` uses `monthly_rate = interest_rate / 12` (US-style monthly
compounding). Canadian fixed-rate mortgages compound **semi-annually**: the effective monthly
rate is `(1 + rate/2)^(2/12) - 1`, which yields a slightly lower payment. For a tool whose
README says "Canadian commercial real estate", every payment is systematically overstated by
~1–2%, which flows into DSCR, cash flow, CoCR, IRR, the stress test (`DebtMetrics` re-uses the
same amortization formula at `analysis/metrics/cash_flow.py:45-54`), and scores.

**Fix:** implement semi-annual compounding behind a constant or per-property field
(`compounding: "semi-annual" | "monthly"`, defaulting to semi-annual), apply it in **both**
`MortgageCalculator` and the `DebtMetrics` stressed-payment block (extract a shared payment
function so the two can't drift). Surface the convention in the mortgage row group (the
user-visible half of old item H6). Update mortgage tests with known-good Canadian amortization
figures.

---

### P1-3. [HIGH] Rate lookups ignore province — same-named cities in different provinces collide (was B7f)

> **Status 2026-12-03 — OPEN, re-verified.** The SQLite rent tables are keyed `PRIMARY KEY (city_key, property_type)` / `(city_key, unit_type)` — no province. `CommercialRentLoader.get_rent_per_sqft` and `ResidentialRentLoader.get_rates` still accept `province` and ignore it. The SQLite migration did not close this.

Unchanged: `data/store.py:51-61` keys the commercial index by lowercased city only;
`CommercialRentLoader.get_rent_per_sqft` (store.py:316-323) and
`ResidentialRentLoader.get_rates` (store.py:332-341) accept `province` and never use it.
Springfield ON and Springfield NS share one entry; whichever was saved last wins, and
case-variant duplicates collapse nondeterministically.

**Fix:** key both indexes by `(city_lower, province_upper)`, thread province through the
loaders, migrate the two rate files (each city entry already stores its province, so migration
is mechanical). `ensure_city_in_rates`, `log_missing_city`, and the rate editors must use the
same composite key. This becomes a natural UNIQUE constraint under Phase 4 (G) — if you choose
to defer it into G, document that decision; do not leave it unowned, because it is the one
remaining silent wrong-rates bug.

---

### P1-4. [HIGH] Financing-input validation: `term_years = 0` crashes; all-cash purchases fail the stress test (was B7b, extended — see N4)

> **Status 2026-12-03 — PARTLY DONE.** The all-cash half is fixed: zero debt shows `N/A (no debt)` for DSCR and the stress test. Still open: `MortgageCalculator(term_years=0)` raises `ZeroDivisionError`, and a negative term silently returns a negative payment. Financing is now global (Settings / menu `f`), so the boundary to validate is the Settings save (`poc_nicegui/app.py` `save_fin`, the per-type lending-rule editor) and the CLI editor — neither checks `term >= 1`.

- `analysis/mortgage.py:15-24`: `term_years = 0` → `n_payments = 0` → ZeroDivisionError on
  either branch. The add form (`ask("Loan term (years)", int, 25)`, menu.py:797), the edit
  flow (field 21, plain `int` cast), and CSV import (`to_int(row, "term_years", 25)`) all
  accept 0 (and negatives).
- **New (N4):** `down_payment_pct = 1.0` (all-cash, reachable by typing `100` into the pct
  prompt) → `loan_amount = 0` → `annual_mortgage = 0` → in `DebtMetrics`
  (`cash_flow.py:44-59`) the `loan_amount > 0` branch is skipped, so
  `stressed_debt = 0 × 1.02 = 0` → `stressed_dscr = 0` → the report shows
  **"Stress Test … FAIL: High Rate Risk" on a debt-free property** (while DSCR shows `inf`).

**Fix:** validate at input boundaries (`term_years >= 1`, `0 <= down_payment_pct <= 1`,
`interest_rate >= 0`) with clear re-prompts/row errors; raise a clear `ValueError` in
`MortgageCalculator` as the backstop; special-case zero debt in `DebtMetrics` (no debt → DSCR
rows and stress test should read "N/A — no debt" or PASS, never FAIL). Unit tests for term 0,
negative rate, 100% down.

---

### P1-5. [HIGH] `_parse_listing_date` silently converts typos to "today", corrupting DOM-derived metrics (was B7e) — and its test locks the bug in (C2 residual)

> **Status 2026-12-03 — OPEN, re-verified.** `ui/menu.py::_parse_listing_date` is unchanged and both locked-in tests (`test_invalid_string_falls_back_to_today`, `test_wrong_format_falls_back_to_today`) still exist. The desktop form uses a date picker, so this now affects the CLI add flow only.

Unchanged: `ui/menu.py:20-30` falls back to today on any unparseable date in the **add** flow
(menu.py:810-811). A typo like `2025-13-01` silently makes a 9-month-old listing look brand
new; DOM = 0 feeds Market Staleness, Seller Bleed, the DOM score component, and city `act_dom`.
The edit flow (the `date` branch, menu.py:391-405) already re-prompts correctly.

`tests/test_menu_listing_date.py:18-22` **asserts the silent fallback**
(`test_invalid_string_falls_back_to_today`, `test_wrong_format_falls_back_to_today`) and must
be rewritten to assert the re-prompt contract.

**Fix:** in the add flow, loop until valid or explicit Enter-for-today; never silently
substitute. Rewrite the two locked-in tests.

---

### P1-6. [LOW — deferred, CSV path being replaced] CSV import cannot set a listing date — every imported property gets DOM = 0 (NEW, N2; fix together with P1-7)

> **Status 2026-12-03 — OPEN, deferred as before.** `ui/csv_handler.py` still hardcodes `listing_date=date.today()`.

`ui/csv_handler.py` has no `listing_date` column anywhere: not in `EXPECTED_HEADERS`
(csv_handler.py:49-59), not in the template (csv_handler.py:267-274), and both save paths
hardcode `listing_date=date.today().isoformat()` (csv_handler.py:205 for the analyzed path,
csv_handler.py:229 for the partial-save fallback). Consequence: every CSV-imported property is
recorded as listed *today*, so Days on Market is 0 — the same metric corruption as P1-5 but
affecting **every** imported row, not just typos. Market Staleness grades GOOD, the DOM score
component zeroes, Seller Bleed under-reports, and city `act_dom` averages are dragged down for
any city populated via CSV.

**Fix:** add a `listing_date` column (ISO format) to `EXPECTED_HEADERS` and the template;
blank → today (documented), invalid → row error referencing the row number. Test: imported row
with a 90-day-old listing date produces DOM ≈ 90 in results.

---

### P1-7. [LOW — deferred, CSV path being replaced] CSV template/headers inconsistencies (was B7i)

> **Status 2026-12-03 — OPEN, deferred as before.** `row_num` still starts at 2; template unchanged.

All three defects unchanged in `ui/csv_handler.py`:
1. The importer reads `construction_cost` (csv_handler.py:163) but it is absent from both
   `EXPECTED_HEADERS` and the exported template — headerless imports can never supply it.
2. The template (csv_handler.py:267-274) omits all eight `ind_*` industrial columns that
   `EXPECTED_HEADERS` includes, so the documented template cannot express an industrial
   property.
3. For headerless files, `row_num` starts at 2 (csv_handler.py:125) even though there is no
   header row — error messages point one row too far down.

**Fix:** single module-level column list used by both the importer and the template writer;
add `construction_cost`, the `ind_*` columns, and `listing_date` (P1-6); base `row_num` on
actual file line numbers. Integration tests per Section D2 (Phase 3).

---

### P1-8. [MED] `PricingMetrics` divides by zero when `original_price == 0` or `asking_price == 0` (was B7c)

> **Status 2026-12-03 — PARTLY DONE.** The desktop form rejects an asking price of 0 and falls back to the asking price when the original price is blank or 0 (`form_logic.py`). The metrics themselves are still unguarded: `PricingMetrics` raises `ZeroDivisionError` for `original_price == 0` and for `asking_price == 0` (re-tested), so a record arriving by CSV, CLI or direct edit still crashes analysis.

Unchanged: `analysis/metrics/pricing.py:45-47` — `price_drop_pct` divides by
`prop.original_price`; `tax_load` and `ltv_ratio` divide by `prop.asking_price`. CSV import
requires `original_price` present but accepts `0`. Also note `IncomeMetrics`
(`analysis/metrics/income.py:25`) divides by `asking_price + construction_cost`, so a zero
price crashes there too.

**Fix:** guard the divisions (0 → 0.0 or an "n/a" sentinel) and reject 0/negative prices at
the input boundaries (add form, edit, CSV). Unit tests for both zeros.

---

### P1-9. [MED] solve_targets' rent lever silently dead for properties with both rent flags user-entered (NEW, N3)

> **Status 2026-12-29 — DONE (v6.3.0).** The rent, rate and down-payment levers were rebuilt in `scoring/target_solver.py`. Earlier note: reproduced: both flags `True`, both rents `None`, `annual_rent=90000` resolves to **$0**. `score_with` still leaves the flags untouched. See R4 for the solver's wider state — the rate and down-payment levers are also dead now.

Interaction between the 2.2.0 two-key freeze and `solve_targets`:

- `scoring/scorer.py:153-158` (`score_with`): the `annual_rent` lever deep-copies the record,
  sets `commercial_rent`/`residential_rent` to `None`, **but leaves
  `commercial_rent_user_entered` / `residential_rent_user_entered` untouched**.
- `analysis/rent_resolver.py:41-50` (tier-1 short-circuit): when both flags are `True` and
  `needs_residential_recalc` is false, the resolver returns
  `(prop.commercial_rent or 0.0) + (prop.residential_rent or 0.0)` — i.e. **$0** — *before*
  the `prop.annual_rent is not None` check at line 52 ever runs.

So for any record with both flags `True` (legacy `rent_manually_entered=True` records fan out
to both flags in `_record_to_prop`, menu.py:955-958, so this includes every pre-2.2.0
manually-entered commercial-only property), the rent-lever probe
`score_with({"annual_rent": hi_r})` analyzes the property at $0 rent, scores ~0, the
feasibility probe fails, and **no rent target is ever suggested** — silently. No data is
corrupted (the deepcopy is discarded), but the offer-price solver's rent lever is dead for
exactly the properties whose owners care most (manually-priced ones).

More generally the tier-1 branch treats "flag `True`, value `None`" as "$0 rent" instead of
"nothing to freeze — fall through". That state can also be produced transiently by any future
caller.

**Fix (two halves, both):**
1. In `RentResolver.resolve()` tier-1, only short-circuit when there is actually a stored
   value to freeze (e.g. require `prop.commercial_rent is not None or prop.residential_rent
   is not None`; if both are `None`, fall through to the normal mode selection).
2. In `score_with` (`scorer.py:156-158`), when overriding `annual_rent`, also set both
   `*_user_entered` flags to `False` in the copied record so the override is honoured.

**Tests:** record with both flags `True` + stored rents → `solve_targets` returns a rent
target when one is feasible; resolver unit test: both flags `True`, both values `None`,
`annual_rent` set → returns `annual_rent`, not 0.

---

### P1-10. [MED] `_edit_city_demographics` treats the `_meta` key as a city (was B7g)

> **Status 2026-12-03 — DONE (moot).** Demographics are rows in the `city_demographics` table since v5.0.0; there is no `_meta` key to mis-handle.

Unchanged: `ui/config_editor.py:233` — `cities_sorted = sorted(data.keys())` includes the
`"_meta"` freshness entry; it is listed, editable, and deletable. Deleting it breaks the
staleness-warning logic in `analysis/analyzer.py:26-39`; overwriting it via "add city" with
name `_meta` would replace it with a population dict.

**Fix:** skip keys starting with `_` in the listing/edit/delete paths; also filter in
`PropertyScorer.load_city_demographics` (scorer.py:45-52) for hygiene.

---

### P1-11. [MED] `_edit_city_distances` "add city" falls through to an error and loses unsaved additions (was B7l)

> **Status 2026-12-03 — OPEN, re-verified.** `ui/config_editor.py::_edit_city_distances` still falls from the `a` branch into `int(choice)` and prints "Invalid." The desktop City data tab is unaffected.

Unchanged: `ui/config_editor.py:190-201` — after `a` + city name, execution falls into
`int(choice)` with `choice == "a"`, prints "Invalid.", and continues. The new city exists only
in memory; the file is written only inside a successful *edit* of some city
(config_editor.py:212-213), so add-then-`0` discards it.

**Fix:** after the add, `continue` (or immediately prompt for centre/distance and save).

---

### P1-12. [LOW] `DaysOnMarketCalculator` crashes on empty/invalid listing_date; negative DOM allowed (was B7k)

> **Status 2026-12-03 — OPEN, re-verified.** `DaysOnMarketCalculator("")` raises `ValueError`; a future date returns a negative count. Live data has two future-dated listings (18 St Vincent St, Goderich — 2027-07-14; 316 Dundas St E, Belleville — 2026-12-31).

Unchanged: `analysis/mortgage.py:55-63` — `date.fromisoformat("")` raises on the
`PropertyInput` default; a future-dated listing produces negative DOM that feeds the scorer.
All current call paths happen to set a date, so this is latent.

**Fix:** empty → today (DOM 0) or a clear error; clamp negative DOM to 0 (or warn).

---

### P1-13. [LOW] Demographics growth hardcodes a 5-year census window (was B7h)

> **Status 2026-12-03 — OPEN, re-verified.** Still `** (1/5)` with 2021/2016 labels in `ui/config_editor.py` and now also in the desktop app's demographics editor (`poc_nicegui/app.py`).

Unchanged: `ui/config_editor.py:278` — `((pop / pop16) ** (1/5) - 1) * 100` with labels
"Population 2021" / "Population 2016" (config_editor.py:265-266). When 2026 census data
arrives, users will enter 2026/2021 figures into fields labelled 2021/2016 and the exponent
stays 5 by luck.

**Fix:** store explicit `population_year` / `population_prev_year`; compute the exponent from
their difference; derive labels from the stored years.

---

### P1-14. [LOW] Expense Ratio row renders raw float artifacts (was B7a)

> **Status 2026-12-03 — OPEN, re-verified.** Reproduced: an expense ratio of 0.07 renders `7.000000000000001%` (`analysis/metrics/income.py`).

Unchanged: `analysis/metrics/income.py:57` — `f"{p.expense_ratio * 100}%"` has no format spec;
`0.07 * 100 == 7.000000000000001` in IEEE-754. **Fix:** `:.1f` (scorer's value parser is
unaffected — it strips non-numerics).

---

### P1-15. [LOW] Hygiene sweep: stray data file + stale coverage config (was B7j; extended — NEW, N1)

> **Status 2026-12-03 — PARTLY DONE.** The stray `json/missing_rent_data copy.json` is gone (the whole `json/` directory left the repo in v5.0.0). Still open: `pytest.ini` lists `--cov=utils` and omits `core/`; `form_logic.py` and `poc_nicegui/` are not in the coverage list either. The N6 edit-ladder points were not re-checked.

- `json/missing_rent_data copy.json` is still tracked. Verify redundancy with
  `json/missing_rent_data.json`, then delete (was B7j).
- **NEW (N1):** `pytest.ini:6` still lists `--cov=utils` — `utils.py` was deleted in 1.6.1.
  Meanwhile the new `core/` package (home of `core/address.py` since 1.6.1) is **not** in the
  coverage list, so `core/address.py` is invisible to the 90% gate. Fix: replace `--cov=utils`
  with `--cov=core`.
- Minor edit-ladder consistency (NEW, N6): the `optional` branch (menu.py:325-339) does not
  strip commas (`1,500` → "Invalid number"), unlike `nodec`/`hotel`; and the
  `optional`/`unit`/`nodec`/`standard`/`lease_type` branches omit the `last_modified` stamp
  that `status`/`pct`/`proptype`/`date`/`notes`/`floors`/`hotel` branches write. Make both
  uniform (or fold into the P2-7/I4 field-descriptor refactor).

---

### P1-16. [HIGH] DOM never stops counting for inactive properties — no end-date concept exists, inflating staleness, Seller Bleed, scores, and city rankings (NEW, N7)

> **Status 2026-12-03 — PARTLY DONE.** Step 1 is done: status flips are dated in `status_history` (`history_logic.py`) since 2026-11-08. The score no longer inflates — the DOM weight is 0 and market signals were moved off the score in v5.7.0. Still open: `DaysOnMarketCalculator` is status-blind, so Market Staleness and Seller Bleed keep growing for inactive records, and `scoring/city_ranker.py` `best_score` still takes the max over inactive entries. Related: R8 (a relisting is not linked to the earlier record).

**Files involved:**
- `analysis/mortgage.py:55-59` — `DaysOnMarketCalculator` computes `date.today() - listing_date`,
  status-blind; there is no field anywhere in the record schema for *when a listing left the
  market*.
- `analysis/metrics/returns.py:74-96` — `MarketMetrics`: Market Staleness grades on raw DOM;
  Seller Bleed = `monthly_carry × (DOM/30) × vacancy` grows without bound.
- `scoring/scorer.py:99,115` — the DOM score component treats higher DOM as *better* (seller
  motivation), so an inactive record's score **inflates** as time passes.
- `scoring/city_ranker.py:81-82` — `best_score` takes the max over **all** scored entries
  *including inactive*; `inact_score` (city_ranker.py:78-79) also aggregates inactive scores.
  (`act_dom` itself is safe — active-only.)
- `ui/menu.py:277-291` — the status edit branch flips active/inactive without recording when.

**What happens:** for a listing still on the market, recomputing DOM to today is *correct* —
that is the metric working. But for a sold/delisted property, DOM keeps growing forever:
re-analyzing a property that sold in 45 days a year later reports DOM ≈ 410. Measured against
the live data (2026-06-12): the 196 inactive records would recompute to an **average DOM of
311 days (max 856)**; 163/196 would grade POOR on Market Staleness and **160/196 would max
out the DOM score component**, inflating their property scores, which then leak into city
opportunity scores via `best_score` and into the city report via `inact_score`. Every
"Re-analyze all" run re-stamps these inflated values into the stored results.

**Fix direction:**
1. Add a `delisted_date` (or `status_changed_on`) field: set automatically when the status
   edit flips active→inactive (and cleared on inactive→active); editable in the edit form.
2. `DaysOnMarketCalculator` takes an optional end date: `DOM = (delisted_date or today) −
   listing_date`. Thread `prop.status`/`delisted_date` through the analyzer.
3. Decide what an inactive record's DOM *means* for scoring: seller motivation is irrelevant
   for a property you can't buy — recommend excluding the DOM component (weight it 0) for
   inactive records rather than feeding a frozen value in. Related design question to settle
   at the same time: should `best_score` consider inactive listings at all? (Recommend
   active-only; a sold property is not an actionable "best deal".)
4. **Backfill caveat:** the true delist dates for the existing 196 inactive records are not
   recoverable. Best available approximations: parse the DOM out of each record's stored
   `"Market Staleness"` results row (the value as of its last analysis), or fall back to
   `last_modified`. Imperfect either way — document whichever is chosen and flag backfilled
   dates (e.g. `delisted_date_estimated: true`).
5. Interaction: H2 (price-history tracking) would record status-change events naturally —
   if H2 lands first, derive `delisted_date` from it instead of a bespoke field.

**Tests:** inactive property re-analyzed twice a simulated year apart → identical DOM,
staleness grade, Seller Bleed, and score both times; active property → DOM grows; status
flip via the edit flow records the date; `best_score`/`inact_score` unaffected by the
passage of time for a static inactive population.

---

## PHASE 2 — Structural / architecture (do before writing the Phase 3 tests)

Order within this phase matters: enums and raw-metrics remove root causes the later moves
depend on.

### P2-1. I2 — Stringly-typed domain concepts → enums at the input boundary

> **Status 2026-12-03 — OPEN.** No enums exist. The hardcoded `["Office", "Retail", "Industrial", "Mixed-Use"]` list is now in three places (`ui/rate_editor.py`, `data/store.py` `_COMMERCIAL_STUB_TYPES`, `poc_nicegui/app.py` `RATE_COMM_TYPES`).
Still fully present. Three inconsistent "commercial types" universes remain:
`models/constants.py::COMMERCIAL_TYPES` (includes Hotel), `ui/csv_handler.py:95`'s local set
(now includes hotel but still excludes nothing else by the same rule), and the rate editors' /
`ensure_city_in_rates`' hardcoded `["Office", "Retail", "Industrial", "Mixed-Use"]`
(`ui/rate_editor.py:17`, `data/store.py:220`). Grades are free-form strings consumers
substring-match; the lease-type dict is duplicated three times (menu add/edit, CSV); the
status resolver `{"a":"active","i":"inactive"}` is duplicated three times. Introduce
`PropertyType` (with `parse()` owning shortcut/case logic), `Severity`, `LeaseType`, `Status`,
`RentMode` in `models/`; normalize once at input boundaries. This permanently eliminates the
B1 bug class.

### P2-2. I1 — Stop persisting display strings as the source of truth (raw metrics dict)

> **Status 2026-12-03 — OPEN.** The scorer still strips characters out of display strings (`scoring/scorer.py` `val()`). One numeric was added alongside (`financing_robustness`). This is now the blocker for R2 (10-year equity multiple) being read cleanly.
Still fully present: `to_record()` saves `results` as pre-formatted `{metric, value, grade}`
display rows; `scoring/scorer.py:70-80` reverse-parses them by stripping characters, needs
`val_prefix("IRR (")`, and `INCOME_METRIC_NAMES` is exported cross-layer purely for
string-matching. Persist a raw `metrics` dict (`{"cap_rate": 6.2, "noi": 31200.0, ...}`)
alongside the display rows; make the scorer read it directly; keep `results` for display.
Unblocks H1/H5 and simplifies the Phase 4 schema.

### P2-3. F3 — Finish address/province consolidation

> **Status 2026-12-03 — OPEN — now three parsers.** `ui/menu.py::_parse_city_province`, the local one in `ui/csv_handler.py`, and `poc_nicegui/app.py::_parse_city_province_simple`. `PROVINCE_CODES` was centralised in `models/constants.py`; the CSV handler still has its own `PROVINCES` set.
The `utils.py` → `core/address.py` move is done; the consolidation is not. `PROVINCES` and
`parse_city_province` are still duplicated with drift: `ui/menu.py:698-711` (menu version) vs
`ui/csv_handler.py:94-120` (CSV version, extra `". "` heuristic). Move one `PROVINCES`
constant and one `parse_city_province` (union of both heuristics) into `core/address.py`,
fully unit-tested; both callers import it.

### P2-4. F1 — Move `_record_to_prop` out of the UI layer

> **Status 2026-12-03 — PARTLY DONE.** `record_to_prop` lives in `analysis/report_builder.py` and both front ends import it. `solve_targets` still takes it as a callback.
Still at `ui/menu.py:900-959`; `scoring/scorer.py:141` still takes it as the
`record_to_prop_fn` callback (layering inversion). Target:
`PropertyInput.from_record(record)` classmethod (or `analysis/serialization.py` owning both
directions), then drop the callback parameter from `solve_targets`.

### P2-5. F2 — Extract the CSV importer's parsing core into `data/csv_import.py`

> **Status 2026-12-03 — Unchanged — still moot.**
**Likely moot — CSV import is slated for replacement after Phase 4.** Skip unless the
replacement import tool wants to reuse the parsing core; in that case design the new tool's
parser as the pure `parse_rows(...)` core from the start instead of extracting the old one.

### P2-6. F5 + F6 — Inject config paths through `DataStore`; make the analyzer I/O-free

> **Status 2026-12-03 — MOSTLY DONE.** All config is in the SQLite `config` table and injected with `set_store()`; the analyzer no longer opens the demographics file (NOI growth is a flat house default). `main.py` still calls `os.chdir`.
Still fully present: module-level CWD-relative constants at `scoring/scorer.py:6-8`,
`analysis/analyzer.py:13`, hardcoded paths in `ui/config_editor.py:162,217`; `main.py:9` still
needs `os.chdir`. `_resolve_noi_growth` still opens the demographics file inside the analyzer
constructor (analyzer.py:22-24) and swallows all exceptions. Give `DataStore` constructor
params + `load_score_config()/load_city_distances()/load_city_demographics()`; pass the
demographics mapping into the analyzer. Fixes test isolation (C3) as a side effect.

### P2-7. I3 + I4 — Split the DataStore god object; replace mixins/edit-ladder with composition

> **Status 2026-12-03 — OPEN — and one part is now broken.** `DataStore` is one class of about 1,200 lines; `PropertyMenu` is still mixin-based. The reach-through this item warned about now fails: `ui/rate_editor.py:9,83` call `self._store._read(self._store._commercial_path)`, and that attribute was removed in v5.0.0 — see R1.
Still fully present: `ui/rate_editor.py:9,83` and `ui/config_editor.py:166,213,229` reach
through `self._store._read/_write`; `scoring/scorer.py:25,32` uses the store as a bare file
utility. `PropertyMenu` is still mixin-based; `_edit` is still a ~330-line special-case ladder
(the N6 inconsistencies live in exactly that ladder). Split into
`PropertyRepository`/`RateRepository`/`ConfigRepository`; replace mixins with composed editor
objects; replace the `_edit` ladder with `EditableField` descriptors and one error path;
extract the shared percent-normalization helper (still copy-pasted six times, including the
`v/100 if v > 1` heuristic whose edge cases — does `1` mean 100%? — should be decided once).

### P2-8. I5 + I6 — Stateless resolver returning `ResolvedRent`; analyzer factory instead of do-everything constructor

> **Status 2026-12-03 — OPEN.** The analyzer still reads `_comm_rent`, `_res_rent`, `_city_rent_per_sqft`, `_comm_sq_ft`, `_imputed_lines`, `_advertised_income` and the `_industrial_*` attributes off the resolver with `getattr`.
Still fully present: `resolve()` communicates via `self._comm_rent`/`self._res_rent`/
`self._city_rent_per_sqft`/`self._comm_sq_ft`, which the analyzer retrieves via `getattr`
(analyzer.py:52-53,63-64); only *some* attributes are reset at the top of `resolve()`
(rent_resolver.py:30-31 resets two of four — `_comm_rent`/`_res_rent` are **not** reset, so a
resolver shared across analyses can in principle leak them on an early exception path). The
no-rent path is still a None-soup (analyzer.py:105-107). Return a frozen result object; add a
pure `determine_rent_mode(prop) -> RentMode`; classmethod factory for the analyzer. Fixing
P1-9 first will reshape tier-1 — coordinate.

### P2-9. F4 — Unify the two missing-data registries

> **Status 2026-12-03 — OPEN.** Both registries still exist, now as the `missing_cities` and `missing_rent_data` documents in the `app_data` table.
Still fully present: `missing_cities.json` (via `log_missing_city`) and
`missing_rent_data.json` (via `ensure_city_in_rates`, store.py:239-254) with different schemas
and no sync. Keep the richer `missing_cities.json` schema, delete the other mechanism — or
(preferred, under Phase 4) derive "missing" as a query over the rates (a city/type is missing
iff no row exists), eliminating the registry entirely.

### P2-10. F7 — Rewrite `bisect_lever`'s walrus-in-tuple expressions

> **Status 2026-12-03 — OPEN.** Verbatim in `scoring/scorer.py` `bisect_lever`.
Still present verbatim at `scoring/scorer.py:173-175`
(`lo = mid if invert else (lo, hi := mid)[0]`). Rewrite as a plain if/else before anyone
touches that function for Phase 5 (E1).

### P2-11. I8 — Stop swallowing exceptions silently

> **Status 2026-12-03 — PARTLY DONE.** Re-analysis now returns an `issues` list of (address, kind, reason) and the desktop app shows it. Still swallowed: `PropertyScorer.load_city_distances` / `load_city_demographics`, `score_with`, and many handlers in `poc_nicegui/app.py` and `scraping/` — 165 broad `except` blocks ending in `pass`/`continue` at last count. Worst case: any exception while analysing on save is reported as "saved without analysis (no market rate yet)".
All instances still present: `analyzer.py:41-42` (`except Exception: pass` — malformed
demographics silently degrades to 2% default), `store.py:244-245`, `scorer.py:41-43,50-52`
(Location silently scores 0 for everyone), `menu.py:625-628` (`_reanalyze_all` counts errors
with zero detail) and `menu.py:648-649` (`_reanalyze_city` — `except Exception: pass`, errors
invisible). Distinguish file-absent (fine) from file-corrupt (tell the user which file and
what error); make the re-analysis loops collect and print `(address, error)` pairs.

### P2-12. I7 — Reconcile the two grading/threshold systems

> **Status 2026-12-03 — OPEN.**
Still present: report grades use hardcoded literals at every `rows()` call site while the
scoring system uses user-configurable thresholds for the same quantities. Either derive grades
from the configurable thresholds (preferred) or document them as deliberately separate and
move the literals to `models/constants.py` with citations.

### P2-13. I10 — Smaller smells (do opportunistically during the above)

> **Status 2026-12-03 — OPEN.** Underscore-named address helpers are still imported across packages; `_sort_key` is still duplicated in `reporting/printer.py` and `ui/menu.py`; the class-body `assert` is still in `pricing.py`; reports are still f-string HTML (which is also where R10 comes from).
All still present: HTML reports as giant `{{`-escaped f-strings (`reporting/property_report.py`,
`reporting/city_report.py`) → move to `reporting/templates/*.html` with `string.Template`;
bare `-> list`/`-> tuple` hints throughout; `PricingMetrics`'s class-body `assert`
(pricing.py:34 — vanishes under `python -O`) → module-level raise or a unit test;
`core/address.py` still exports underscore-named functions (`_display_address`,
`_parse_address_sort`) used across three packages — rename without underscores;
`models/constants.py` mixes UI shortcut maps with benchmark data; `main.py:9` `os.chdir`
(falls away with P2-6); duplicated `_sort_key` (verbatim in `reporting/printer.py:58-64` and
`ui/menu.py:655-662` — `_pick_index` correctness depends on them staying identical; move to
`core/address.py`).

---

## PHASE 3 — Test-suite repairs and missing integration tests

### P3-1. C1 — Shrink the coverage omit list after the Phase 2 moves

> **Status 2026-12-03 — OPEN.** `.coveragerc` still omits all of `ui/*`. `record_to_prop` has moved out, so the omit list can shrink; `form_logic.py` should be added to the coverage list.
`.coveragerc` still omits all of `ui/*`, which still contains `_record_to_prop`, the whole CSV
importer, the rate editors' averaging rule, and `_parse_listing_date`. After P2-4/P2-5 move the
logic down, shrink the omit list to genuinely interactive modules. Pair with the N1 pytest.ini
fix (P1-15).

### P3-2. C3 — Test isolation from live data files

> **Status 2026-12-03 — DONE.** Tests use temporary databases and the embedded defaults in `data/seeds`; nothing reads a live `json/` file and the `SCORE_CONFIG_PATH` patches are gone.
Still fully present (verified: `tests/test_scoring_city_ranker.py:332,592,629` open
`json/score_weights.json` directly and assert live config values; multiple tests patch
`scoring.scorer.SCORE_CONFIG_PATH`/`CITY_DISTANCES_PATH` module constants; analyzer tests for
real cities read the repo's live `json/city_demographics.json`). Resolved structurally by
P2-6; then convert the live-config assertions into a clearly-named config-sanity module or
drop them.

### P3-3. C4 — Tighten weak assertions

> **Status 2026-12-03 — PARTLY DONE.** Two of the three named tests no longer exist (the IRR rework replaced them); `test_em_grade_poor` remains. No fresh audit was done.
Re-audit and fix: tests that assert only `isinstance(..., float)` or accept either of two
grades (e.g. `test_irr_negative_cash_flow_returns_minus100`, `test_calc_irr_dnpv_zero`,
`test_em_grade_poor` per the original review). Rename pure coverage tests `..._does_not_crash`.

### P3-4. D1 — Save → reload → re-analyze idempotency, parametrized over every property type

> **Status 2026-12-03 — PARTLY DONE, unchanged.** Floors are parametrised over all eight types; there is still no full rent / metric / vacancy round-trip suite.
Partially covered since the original review (`test_floor_preservation_all_types.py` does the
round-trip for floors; `test_reanalysis_*` cover rent components). Still missing: one
parametrized suite asserting **identical resolved rent, identical metric values, identical
NOI-growth source label, identical vacancy** across two full round-trips for all eight types.
This is the regression net for P1-1 and any future ratchet.

### P3-5. D2 — CSV import end-to-end

> **Status 2026-12-03 — Unchanged — deferred.**
**Deferred — CSV path being replaced after Phase 4.** Do not invest here; write the
equivalent suite against the replacement import tool instead. (Original scope, for reference:
header-based file with all types, headerless order, encoding fallback, row-error numbering,
partial-save fallback round-trip, listing-date handling.)

### P3-6. D4 — Menu flows under scripted stdin

> **Status 2026-12-03 — OPEN.** No CLI delete-flow test. (The desktop equivalent, `form_logic.resolve_row_index`, is tested.)
Partially covered (`test_menu_optional_field_edit.py` covers the old B4 crash path). Still
missing: the delete flow (sorted-display index → raw index remapping when file order differs —
correct today at menu.py:510-533 but completely untested), and the edit-then-reanalyze flow.

### P3-7. D5 — `solve_targets` round-trip sanity

> **Status 2026-12-03 — OPEN — and the property would fail today.** The solver tests use mocks only. Run on all 551 active listings scoring under 99.5 (2026-11-21): 39% of returned price targets actually reach 99.5, 86% land within one point, the worst lands at 89.5. See R4.
Still missing: apply the suggested price target, re-analyze, assert score ≥ 99.5; assert `{}`
for an already-perfect property; never suggest price above asking or rent below current. Also
the regression test for P1-9.

### P3-8. D6 — Store-index integrity for bulk re-analysis

> **Status 2026-12-03 — MOSTLY DONE.** `tests/test_reanalyze_city.py` covers multi-city updates and frozen rents; `test_reanalyze_issues.py` covers the error list. Not the exact three-properties-two-cities test specified.
Still missing: `_reanalyze_all`/`_reanalyze_city` rely on positional in-place updates
(menu.py:610-651); ≥3 properties across 2 cities, assert each record receives its own update.

---

## PHASE 4 — G: Storage migration JSON → SQLite (re-scoped, no longer #1)

> **Status 2026-12-03 — DONE.** Properties moved to SQLite in v4.0.0; rates, config and every remaining JSON document followed in v5.0.0, with a `user_version` migration runner (currently schema v7). Not delivered from the list below: the public API is still positional (`update_property(index)`, `delete_property(index)`), identity is still `UNIQUE(address, listing_date)`, the rent tables have no province in their key (P1-3), the missing-rates registry was not replaced by a query (P2-9), and price history is stored inside each record's JSON rather than in its own table.

Still recommended; the driver is now **identity and constraints**, not crash safety (B6's
atomic writes + `.bak` closed the corruption window). What it still buys: stable primary keys
(kills the sorted-index → raw-index remapping and the `(address, listing_date)` dedupe-key
fragility — editing an address currently changes the identity key in `save_property`,
store.py:105-110), UNIQUE(city, province, type) for rates (structural fix for P1-3), a
derivable missing-rates view (kills P2-9's registry sync problem), an append-only
`price_history` table (unblocks H2), `:memory:` test speed.

Scope and migration caveats are unchanged from the original Section G: migrate `properties`
(+ rates if convenient); keep score weights / demographics / distances as hand-editable JSON;
keep `properties.json` untouched as the automatic backup; verify round-trip counts;
`user_version`-pragma migration runner; no new dependencies. Doing this **after** P2-1/P2-2
means the schema can store raw metrics and enum-typed columns directly instead of
re-migrating later.

---

## PHASE 5 — E1: Performance (after P2-6/P2-7 centralize loading)

> **Status 2026-12-03 — PARTLY DONE — measured 2026-11-21 on 1,016 properties.** Config documents are now cached per process. Still open, with timings: the Investment report and Negotiation targets take about 0.31 s per property (about 5 minutes for the portfolio; 392 database opens per property); a portfolio refresh takes 1.9 s on the UI thread, 74% of it opening connections, because `DataStore._connect` runs the whole schema script on every open and the scorer reloads the score config, distances and demographics for every property; `update_property` / `delete_property` re-read every row to resolve a list position (about 15 ms each, so Re-analyze all grows with the square of the portfolio); the rent loaders load a whole table per lookup. Items 3 (60 iterations) and 4 (`_scan_existing_cities` per property at CLI start) are unchanged.

Still fully present, plus one new contributor:

1. `_open_report` (menu.py:537-550) runs `solve_targets` per property — up to 4 levers × 60
   bisection iterations × (deepcopy + `_record_to_prop` + full analyzer + `to_record` +
   `score_property`) each. ~476 properties → worst case ~114k full analyses per report.
2. Every `score_property` re-reads `score_weights.json` + `city_distances.json`; every
   analyzer construction re-reads `city_demographics.json`; every resolve re-parses both rate
   files.
3. Bisection: 60 iterations (scorer.py:168) vastly exceeds the display rounding; ~20 + an
   early-exit when the bracket is narrower than the rounding quantum suffices.
4. **NEW (N5):** `PropertyMenu.__init__` → `_scan_existing_cities` (menu.py:51-56) calls
   `ensure_city_in_rates` once per saved property at every startup, and since 2.1.0-b each
   call re-reads **both** rate files and runs the full zero→None migration scan over every
   city (store.py:192-215). With 476 properties that is ~950 full file parses before the menu
   even prints. Fix: scan unique `(city, province)` pairs once, and run the stub migration
   once per process (or only when a write occurs).

Fix direction otherwise unchanged: mtime-validated caches on `DataStore` (or load-once-and
-pass-down per operation), cut bisection iterations, short-circuit `score_with` for `None`-score
records before deep-copying, `n/total` progress output.

---

## PHASE 6 — Feature ideas (priority order, unchanged unless noted)

- **H1. Sensitivity matrix in the HTML report** — **[DONE 2026-12-03, different form — Deal sensitivity and Vacancy sensitivity reports]** — DSCR / cash-flow grid across rate ±2% ×
  vacancy ±5% per property; machinery is cheap pure constructions; HTML only. Best done after
  P2-2 (raw metrics) so it doesn't parse display strings.
- **H2. Price-history tracking** — **[DONE 2026-12-03]** — append `{date, asking_price}` events; honest Price Drop %,
  price-cut velocity signal. Natural child table under Phase 4.
- **H3. Surface the offer-price solver in the terminal** — **[PARTLY 2026-12-03 — the Negotiation targets report exists; nothing in the terminal view. Fix R4 first: the solver is unreliable]** — show `solve_targets` output in menu
  option 2. Gate behind Phase 5 so a single view stays instant; fix P1-9 first or the rent
  target will be missing for manually-priced records.
- **H8. Financing-parameter optimizer (NEW — owner request 2026-06-12)** — **[PARTLY 2026-12-03 — the Financing Robustness rows show the break-even rate and amortization margins per deal; there is no combined search. Note that financing is now global per asset class, so `solve_targets`' rate and down-payment levers return nothing (R4)]** — treat loan term,
  interest rate, and down payment as **dynamic levers** and search for the most effective
  combination, answering: *"could this unprofitable deal be made profitable with the right
  financing structure?"* Today `solve_targets` bisects rate and down payment only
  **individually** toward a 100 score and ignores `term_years` entirely; there is no combined
  view. Design notes:
  - **Define "most effective" explicitly** — it is not self-evident: more down payment always
    improves DSCR and cash flow but dilutes CoCR/IRR (leverage). Recommended objective:
    *deal viability at minimum equity* — the smallest down payment (then cheapest rate,
    longest term) that clears configurable gates (e.g. DSCR ≥ 1.20, annual cash flow > 0);
    secondarily report the max-CoCR combination for comparison.
  - **Constrain to realistic lender bounds** or the optimum is trivially "100% down / 1%
    rate": e.g. term 15–30 yrs, rate within a configurable band around the user's quote,
    down payment 20–50%. Make the bounds user-configurable like the score weights.
  - **The machinery is already cheap** — NOI does not depend on financing, so it can be
    computed once per property; each grid point is just `MortgageCalculator` +
    `DebtMetrics`/`CashFlowMetrics` (pure arithmetic, no resolver/file I/O). A full sweep
    (≈16 terms × 40 rates × 30 down-payment steps ≈ 20k payment computations) runs in
    milliseconds per property. No bisection needed.
  - **Surfacing:** a "FINANCING" block in menu option 2 and/or the HTML report next to the
    existing TARGETS output — show the viability frontier ("works at ≥27% down @ 5.5%/25yr;
    does not work at any term above 6.25%") rather than a single magic tuple. Pairs naturally
    with H1's sensitivity matrix (same grid, different rendering).
  - **Prerequisites:** P1-4 first (term=0 validation and the all-cash stress-test edge are
    exactly the corners a parameter sweep will hit); P1-2 (semi-annual compounding) before
    trusting the absolute outputs, since a ~1–2% payment error moves the computed viability
    boundary.
- **H4. Break-even rent metric** — **[OPEN 2026-12-03]** — rent required for DSCR ≥ 1.20 at current financing;
  compare to market, report margin of safety.
- **H5. Portfolio summary view** — **[DONE 2026-12-03 — Pipeline summary report]** — flat rollup across properties (cash flow, equity deployed,
  weighted cap/DSCR, counts). Easier after P2-2.
- **H7 (residual). Restore-from-backup menu entry** — **[OPEN 2026-12-03 — and the premise changed: the `.bak` file went away with SQLite, so there is currently no backup of `db/properties.db` at all]** — the `.bak` rollback file now exists
  (2.7.1); add a menu action listing/restoring it. (The original H7's "atomic backups" half is
  done; H6 was folded into P1-2.)

---

## SECTION N — NEW issues found during this verification pass (2026-06-12)

Full write-ups are inline above; index here for traceability:

- **N1. Stale coverage targets in `pytest.ini`** — `--cov=utils` references a module deleted
  in 1.6.1; `core/` (which now holds `core/address.py`) is absent from the coverage list, so
  that module is invisible to the 90% gate. → folded into P1-15 / P3-1.
- **N2. CSV import hardcodes `listing_date` = today (no column exists)** — every imported
  property gets DOM 0, corrupting Market Staleness, the DOM score component, Seller Bleed,
  and city `act_dom`. → P1-6.
- **N3. Resolver tier-1 short-circuit returns $0 when both user-entered flags are set but the
  copied record's rent values are `None`** — silently kills `solve_targets`' rent lever for
  both-flag (incl. all legacy `rent_manually_entered`) records; the flag/value-None state is
  treated as "$0 rent" instead of "fall through". → P1-9.
- **N4. All-cash purchase fails the stress test** — `down_payment_pct = 1.0` → loan 0 →
  `stressed_debt = 0` → `stressed_dscr = 0` → "FAIL: High Rate Risk" on a debt-free property.
  → folded into P1-4.
- **N5. Startup does ~2×N full rate-file parses + migration scans** — `_scan_existing_cities`
  calls `ensure_city_in_rates` per property; each call re-reads both rate files and re-runs
  the zero→None migration over all cities. → folded into Phase 5 (E1).
- **N6. Edit-ladder inconsistencies** — the `optional` branch doesn't strip commas (unlike
  `nodec`/`hotel`), and about half the edit branches forget the `last_modified` stamp.
  → folded into P1-15 / P2-7.
- **N7. DOM never stops counting for inactive properties** (found 2026-06-12, owner-flagged) —
  no end-date field exists, so sold/delisted records' Days on Market grows forever, inflating
  Market Staleness, Seller Bleed, the DOM score component (higher DOM = higher score), and
  leaking into city rankings via `best_score`/`inact_score`. 196 inactive records affected
  (avg recomputed DOM 311 days, max 856; 160 would max the DOM score component). → P1-16.

---

## SECTION R — Added 2026-12-03 (found in the November–December 2026 review)

None of these were in the June list. Each was verified against the code or the live data;
measurements are on **active, scored listings** unless stated. Background, evidence and the
agreed approach for R2–R5 are in `docs/review-2026-11-decisions.md`.

**Do not add these as defects — they are by design** (see that document, Part 1): income priced
at the city-average rent, vacancy by property type for commercial listings, the 5,000 sq ft
default when no area is posted, leaving out closing and selling costs, the 25-year hold, and
CMHC terms on 5+ unit residential buildings.

### Broken or wrong today

#### R1. [HIGH] The terminal rate editors crash (menu options 7 and 8)
`ui/rate_editor.py:9` and `:83` call `self._store._read(self._store._commercial_path)` /
`_residential_path`. Those attributes were removed from `DataStore` in v5.0.0, so both editors
raise `AttributeError` on the first line (re-tested). Nothing caught it because `ui/*` is
excluded from coverage. The desktop Rates tab works.
**Fix:** rewrite both on `load_commercial_rate_rows()` / `save_commercial_city()` and the
residential equivalents — or retire the terminal editors. Add a test either way.

#### R2. [HIGH] Equity multiple is the same for every listing at a 25-year hold
The scoring ramp (1.0–3.0×) and the grade lines (1.2 / 1.5 / 2.0×) are the industry figures
for a 5–10 year hold. At 25 years the median is 6.5× and 98% of listings are above the
ceiling, so 10% of the score is a constant.
**Agreed approach:** add a second pass of the returns engine at a 10-year hold and score on
that; keep IRR on the hold setting. Details and expected numbers in the decisions document,
Part 2 item 2. **Stopgap, no code:** Settings → Scoring → Equity Multiple ceiling 15.6 for a
25-year hold, 9.0 for 20.
Related, not yet decided: the multiple sums only the positive years
(`analysis/metrics/returns.py:54`), so a listing that loses money every year and is rescued
by the sale still reports a strong multiple (174 of 397 sampled listings had a negative year;
one reports 3.50× where 1.15× is the figure on total equity put in). The README documents the
current formula, so changing it is a decision, not a bug fix.

#### R3. [HIGH] Exit cap rate and Market cap rate entered on the form are lost
`poc_nicegui/app.py` collects both; `to_record` / `build_partial_record`
(`analysis/analyzer.py`) never store them and `record_to_prop` never reads them. They apply to
the first save only and disappear on any re-analysis or edit.
**Done when** a saved override survives "Re-analyze all" and prefills on edit.

#### R4. [HIGH] The solver ("What would make this a 100/100?") is unreliable
Run on all 551 active listings scoring under 99.5:
- Interest rate and down payment: no answer on any listing. Financing is global per asset
  class, so the values the solver changes on the record are ignored.
- Price and rent: an answer for about two thirds. Of those, 39% actually reach 99.5 when
  applied, 86% land within one point, the worst lands at 89.5.
- No answer at all for 189 listings.

Causes: above a 10% cap rate the score is cut by up to 10%, so a 100 only exists while the
cap rate is between about 9% and 10.2%; `bisect_lever` assumes the score only rises as price
falls; answers are rounded after the search; the rent lever replaces the listing's commercial
and residential rents with one figure, which changes how mixed-use is treated; and P1-9.
**Owner's requirement:** it must show how to reach 100. Where no single change can, say so
and show the best reachable score. Subsumes P1-9, P2-10 and P3-7.

#### R5. [MED] Property tax is entered but not used
`property_taxes` is read only for the Tax Load row (`analysis/metrics/pricing.py`). Changing a
listing's tax to zero or to ten times its value leaves NOI, cap rate, debt coverage and score
unchanged (re-run on four listings).
**Owner directive:** tax is its own line, not bundled into the expense ratio. The ratios must
become ex-tax at the same time or tax is counted twice (median NOI −16%). Starting ex-tax
ratios, the NNN exception and the expected effect are in the decisions document, Part 2
item 1.

#### R6. [MED] Hotel Seller Bleed is always $0
Hotel vacancy is 0 in the formula, so every hotel shows `$0` however long it has been listed.
**Agreed approach:** bleed on the shortfall against a provincial average occupancy; where the
occupancy entered is not specific to the hotel, flag the row instead of showing `$0`.
Related, not yet decided: the fixed $5,000 / $25,000 grade lines never trigger for
multi-family (5 of 220 grade FAIR or GOOD; at a median $162 a month it takes 31 months to
reach the first line), so "longer listed = better" shows for office and mixed-use only.

#### R7. [MED] Edit-save deletes by list position
`poc_nicegui/app.py:806` calls `store.delete_property(edit_ctx["index"])` with a position
captured when the form opened; `edit_ctx["orig_key"]` is captured and never used. The delete
and the insert are separate transactions. If the list shifts in between, the wrong record is
deleted. `DataStore.update_property` / `delete_property` take positions throughout.
**Fix:** address rows by `id` (or by the `(address, listing_date)` key) and do the replace in
one transaction. This is the stable-identity benefit Phase 4 was meant to deliver.

#### R8. [MED] A relisting is not linked to the earlier listing
Six long-listed 90+ listings were checked against their public listings on 2026-12-03: all
six had been relisted under new MLS numbers at lower prices. The database has one address
that appears twice and three status flips back to active, so come-backs are not being
captured. Consequences: "inactive" cannot be read as "sold", time on market is understated,
and an expiry looks the same as a sale.
**Direction:** match on normalised address when a listing is added or re-activated and carry
the history forward; record the outcome when a listing goes offline (expired, relisted, gone).

#### R9. [MED] The terminal app and the desktop app use different databases
`main.py` opens `DataStore(seed=True)` with the default path (`./properties.db`, a separate
file of under 200 KB last written on 25 November); the desktop app opens `db/properties.db`
(about 7.9 MB, the live data). `main.py` also runs
`migrate_vacancy_rate_to_null()` on every start, which would clear the vacancy overrides the
desktop form lets you set if the two were ever pointed at the same file.
**Decide:** retire the terminal app, or point it at `db/properties.db` and remove that call.

#### R10. [MED] Report pages can be broken by listing text
Every generator in `reporting/` embeds its data with `json.dumps` inside a `<script>` block,
which does not escape `</script>`. `reporting/property_report.py` also inserts address,
notes, MLS number, type and city into the page unescaped, as does `reporting/city_report.py`
for city. Confirmed: an address containing `</script><script>…` runs. The text comes from
scraped listings and CSV imports, and the report frame shares the app's origin.
**Done when** such an address and a note containing an `<img onerror>` tag render as text in
every report.

#### R20. [HIGH] Expense ratios must be dynamic and come from Settings — nothing stored per listing, nothing hardcoded (found 2026-12-08; owner decision 2026-12-08)
> **Status 2026-12-08 — DONE in v5.11.0** (commit `af37eef`, branch `dynamic-expense-ratios`;
> not merged or pushed yet). Built as specified below, with these differences: Mixed-Use has
> no building-wide entry in the new document (it was never used — the component engine has
> its own ratios); the Mixed-Use commercial ratio stays in the `screener` document and is
> edited from the same Settings card; saving in Settings re-analyses automatically. The same
> branch also fixes `data/store.py`, which did not import on main (commit `6793a52`).
> Still open: three inactive Multi-Family records with no unit mix (341 Division St, Kingston;
> 194-196 Augusta St, Ottawa; 20-22 Charlotte St, Belleville) cannot be re-analysed and keep
> their June results at 40%.

**Owner decision (2026-12-08):** every listing uses the percentage currently set for its type
and lease. When a percentage is changed, every listing follows it. Existing records are moved
to the correct values; it does not matter which old values were typed on purpose. No ratio is
written in the Python.

**What is wrong today** (main at v5.10.0, `068d37a`):
- The ratio is frozen on the record. `PropertyInput.__post_init__`
  (`models/property_input.py:101-107`) overwrites a blank ratio with the default, `to_record`
  (`analysis/analyzer.py:435`, also `:60`) stores that resolved number, and `record_to_prop`
  (`analysis/report_builder.py:45`) feeds it back on every re-analysis. This is the same
  ratchet as P1-1, never fixed for the expense ratio. All 1,050 records carry a stored ratio.
- The desktop form prefills the field from the record and saves it again
  (`poc_nicegui/app.py:744`, `form_logic.py:557`). Only the terminal type-edit and
  lease-edit paths clear it (`ui/menu.py:524,558`).
- The percentages are hardcoded:
  - `models/constants.py:84` `EXPENSE_RATIO_DEFAULTS` (office .42, retail .38, industrial .33,
    mixed-use .42, retail-office .41, multi-family .45, residential .40, hotel .63, nnn .08)
  - `models/constants.py:108` `EXPENSE_RATIO_RANGES` (the "low / high for this type" warning
    bounds, read by `analysis/metrics/income.py:53`)
  - `models/property_input.py:107` literal `0.40` for a listing with no type yet
  - `analysis/analyzer.py:234-235` mixed-use NNN and residential components read the constants
  - `reporting/vacancy_report.py:28` `_DEF_EXPENSE_RATIO = 0.40`
  - Already in config, no change needed: `mixed_use_commercial_gross_expense_ratio`
    (`screener` document) and `expense_ratio_if_none_stated` (`data/seeds/mli_screen.py`).

**Measured on a copy of the live database, 2026-12-08** (1,050 records, 552 active, 527
active and scored):
- 178 non-mixed-use records hold a ratio that is not their type's (65 active); 176 were
  created February–June 2026, before per-type ratios. Multi-Family 86 at 40% (should be 45%),
  Retail 40 at 40% (38%), Office 25 at 40% (42%), Retail-Office 11 at 40–42% (41%), Hotel 5 at
  40% (63%), Industrial 5 at 40% (33%), and 6 Retail tagged NNN at 38–40% (8%).
- 280 Mixed-Use records also hold a stale 40–42%. Their score does not use it (the component
  engine has its own ratios), but the vacancy stress report does (`reporting/vacancy_report.py:42`).
- Active scored listings whose score moves once the type percentage is used: 47 by more than
  1 point, 17 by more than 5, 4 by more than 15. Three leave the 75+ band and two drop from
  50–75 to under 50; none cross a band upward.
- By type, median score before → after: Hotel (2) 83.2 → 42.2; Multi-Family (21) 33.5 → 28.8,
  with 75+ going from 3 to 1; Retail (17) 67.1 → 72.8; Industrial (3) 42.0 → 49.2; Office
  (14) 38.0 → 36.3; Retail-Office (7) 46.2 → 45.2; Mixed-Use unchanged.
- Largest moves: 111 St Lawrence St, Merrickville (hotel) 93.8 → 48.7; 92 Courthouse Square,
  Goderich (hotel) 72.6 → 35.8; 19 Moore St, Carleton Place (retail NNN) 21.5 → 38.6;
  329 Richelieu Avenue, Ottawa 66.5 → 50.5; 11 Albert St, Chalk River 77.8 → 63.3;
  331 7th St E, Cornwall 90.2 → 78.3; 48 Stephen St, Kingston 78.2 → 67.1.

**What to build:**
1. **One settings document for the percentages** (`expense_ratios`, in the `config` table,
   shipped defaults in `data/seeds/`, loader with `set_store` like `underwriting_config`):
   the ratio per property type, the NNN ratio, the ratio for a listing with no type yet, and
   the warning ranges per type. Seed it with today's numbers so nothing moves except the
   stale records. It must reach existing databases, not only new ones (the v5.7.2 lesson).
2. **A Settings editor** in the desktop app: one row per type, plus NNN and "no type".
   Saving re-analyses every listing, or says plainly that "Re-analyze all" is needed.
3. **Resolve at analysis time, never store the result as an input.** Follow the vacancy
   pattern (`_resolve_vacancy_rate`, `analysis/analyzer.py:122`): `PropertyInput.expense_ratio`
   stays blank unless overridden; a resolver returns the ratio and its source (type, NNN, or
   override). Everything that reads `prop.expense_ratio` uses the resolved value:
   `analysis/metrics/income.py:39,51,97`, `analysis/metrics/property_types.py:27-31`,
   `analysis/analyzer.py:273,339`.
4. **Records:** `expense_ratio` holds an override or nothing. Add `expense_ratio_applied` and
   `expense_ratio_source` for the reports, the way `vacancy_source` is stored. Reports read the
   applied value (`analysis/report_builder.py:160`, `reporting/property_report.py:958`,
   `reporting/vacancy_report.py:42`).
5. **One-time data step (schema migration):** blank `expense_ratio` on every record, then
   re-analyse. All of them, per the owner decision.
6. **Remove the hardcoding** listed above. The two constants dictionaries go; the seed file is
   the only place the shipped numbers appear.
7. **Terminal paths:** `ui/menu.py:322,1300`, `poc_nicegui/app.py:980` and
   `ui/csv_handler.py:181` already pass blank or the entered value and need no special
   handling once 3 is in; the reset code at `ui/menu.py:524,558` becomes unnecessary.

**Implementation choice made here, not stated by the owner:** the Expense ratio field stays on
the listing form as an optional override, exactly like Vacancy rate — blank follows Settings,
a typed value is kept and labelled "override" on the report. If no per-listing override is
wanted at all, remove the field instead; steps 1–6 do not change.

**Done when:**
- Changing Multi-Family from 45% to 47% in Settings and re-analysing moves every Multi-Family
  listing without an override to 47%, and changing it back restores them.
- After the migration no record holds a stored ratio, and the numbers above reproduce
  (Merrickville about 48.7, Goderich about 35.8).
- Changing a listing's type or lease picks up the new percentage with no extra step.
- A typed override survives "Re-analyze all" and blanking it returns the listing to Settings.
- No expense-ratio number remains in any `.py` outside `data/seeds/`.
- The 21 test files that reference the ratio pass; those importing `EXPENSE_RATIO_DEFAULTS`
  read the config instead.

**This must land before R5.** The ex-tax ratios go into the same settings document; with the
ratchet still in place they would never reach existing records.

Workaround until then: edit the listing in the desktop app, blank the Expense ratio field,
save. That re-freezes it at the current type percentage.

Not a defect: duplexes, triplexes and fourplexes are correctly typed Multi-Family (45%). A
search on 2026-12-08 found no published ratio specific to 2–4 unit buildings and nothing
supporting a lower figure for them.

### Hardening

- **R11. Web mode is open to the network.** `CPA_WEB=1` runs `ui.run(port=8080)` and NiceGUI
  binds `0.0.0.0` outside native mode, with no login. Bind `127.0.0.1`. The UI state (`_ui`,
  `state`, `FIELDS`, `_draft`, `edit_ctx`) is module-level, so two browser tabs overwrite each
  other's edits.
- **R12. The "read-only" query box can write.** `form_logic.is_readonly_sql` blocks
  `PRAGMA x = y` but not `PRAGMA x(y)`; `PRAGMA journal_mode(wal)` ran and persisted. It also
  rejects harmless queries containing words such as "update" inside a string. Open that
  connection read-only (`file:…?mode=ro`, `uri=True`) instead of filtering keywords.
- **R13. URL import accepts any URL that contains "realtor.ca"** (`poc_nicegui/app.py:951`),
  including in a query string. Parse the host.
- **R14. `properties.json` (2.8 MB of the listing pipeline) is still tracked in git** and
  pushed. Untrack it; rewriting history is the owner's call.
- **R15. `requirements.txt` is unpinned and incomplete** — `nicegui`, `pywebview` and
  `pyinstaller` are missing.
- **R16. There is no backup of `db/properties.db`.** The `.bak` copy that H7 relied on went
  away with the JSON files.
  > **Status 2026-12-08 — PARTLY DONE** (commit `919e8db`, branch `dynamic-expense-ratios`):
  > the database is now copied automatically before every schema upgrade
  > (`db/properties.backup-schema-v<N>-<date>-<time>.db`) and the upgrade is refused if the
  > copy fails. Still open: no routine backup between upgrades, and old backups are never pruned.

### Decisions still with the owner

- **R17. CELOC grading.** Purpose: show which properties are good for a commercial equity
  line of credit, to speed up portfolio expansion. The 40 / 60 / 80 lines are in the first
  commit with no recorded reasoning. The Refi Headroom row already calculates how much more
  debt a property's income supports: 95 of 556 listings have it, including 50 that grade
  NO CELOC. Option: grade CELOC from Refi Headroom.
- **R18. Flags from listing data for the top band.** The listings scoring 90+ are not being
  bought (median 118 days listed, 39% over 180 days). They are mostly buildings priced far
  below the local norm; of six checked, three were vacant or part vacant. Candidates, none
  needing verified rents: price per sq ft or per unit under about 60% of the city median for
  the type; "vacant" in the listing text; repeated price cuts; the same address under a new
  MLS number (R8).

### Unfinished work sitting outside main

- **R19. Construction financed loan-to-cost.** Owner directive of 2026-07-18, with a
  construction-viability score penalty. It exists only as 14 uncommitted files in the worktree
  `.claude/worktrees/wizardly-almeida-d51e33`. Main still treats construction as cash
  (`analysis/metrics/cash_flow.py:10`). That worktree predates v5, so its config changes target
  a file that no longer exists and must be redone against `data/seeds` plus a schema backfill.
  > **Status 2026-12-10 — COMMITTED, not merged.** All six worktrees with uncommitted edits were
  > committed on their own local branches (nothing pushed): construction loan-to-cost `93c56d4`
  > (`claude/59-main-st-rating-e24c52`); the superseded cash-funded "Leverage Scope" warning
  > `913ceaf` (`claude/zen-mendeleev-2b25e6`); v5.7.4 confirm-before-re-analyze `35b5c54`
  > (`fix-st-marys-rent-key`, on top of the unpushed v5.7.3 rates fix `5f55a93`); scraper lookup
  > diagnostics `75548d7` (`claude/playwright-firefox-launch-fix-7a30e2`); and two data snapshots
  > `abd5d9d`, `80c4f29` that are history only. The porting work described here is still to do.
  > **Status 2026-12-10 (later) — PORTED, awaiting merge.** Two pushed branches bring the unmerged
  > work onto current main: `desktop-and-scraper-fixes` (v5.11.1: rates cell-edit save, confirm before
  > Re-analyze all, Firefox fail-fast, lookup diagnostics) and, stacked on it, `construction-loan-to-cost`
  > (v5.12.0: this item, with schema v9). The five old `claude/` branches were renamed without the prefix
  > and are kept as history only.
  > **Status 2026-12-10 (final) — DONE.** Both branches merged (PRs #94 and #95; main is v5.12.0).
  > The owner kept the construction score markdown. The old branches and their worktrees, and the two
  > obsolete `claude/` branches on GitHub, were deleted at the owner's instruction.
- Five other worktrees hold uncommitted changes: `zen-mendeleev-2b25e6` (7 files),
  `deal-quality-scoring-diagnosis-c05e48` (4), `nostalgic-blackwell-b129cb` (2),
  `laughing-greider-3cfb36` (1), `reverent-raman-20e536` (1). Review before deleting any.

### Records to correct in the live data (as of 2026-12-03)

- `1 SAMPLE St`, Toronto (MLS X12345) — a test record; it scores 91.
- 359-363 Bank St and 84-96 Hinton Ave N, Ottawa — unpriced, entered at $1 and flagged in
  notes; both score 90 and sit at the top of CELOC.
- 18 St Vincent St, Goderich (listing date 2027-07-14) and 316 Dundas St E, Belleville
  (2026-12-31) — future listing dates, giving negative days on market (P1-12).
