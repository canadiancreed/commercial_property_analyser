# CMHC MLI cash-cap screen

`analysis/mli_screen.py` · report `reporting/mli_screen_report.py` · CLI menu `m` ·
desktop app → Reports → "CMHC MLI cash-cap screen" · settings: config doc `mli_screen`
(shipped defaults in `data/seeds/mli_screen.py`).

For every **existing** listing with 5+ residential units (mixed-use also has to pass
CMHC's 30% non-residential rule), the screen works out which CMHC tier its rents
earn, a normalized NOI, the real maximum insured loan, the cash needed at the asking
price, and the highest price that fits the cash cap. It's a separate screen: no
stored result or score changes.

## Inputs

- **Rents:** the tool's own resolved rents, the same input every other analysis
  uses. That's the ad's figure where the listing gives one, else the city market rate
  for each bedroom type. When the ad gives only a building residential total, the
  total is split across the unit types in proportion to the market rents (an equal
  split if the city has none), and the result is flagged `AD_TOTAL_ALLOCATED` /
  `AD_TOTAL_EQUAL_SPLIT`.
- **Optional listing fields, read when present:** `ad_noi`, `ad_expenses`
  (`{item: annual $}`), `other_income` (annual $), `vacant_units` (count).
- **Median renter household income:** CMHC's XLSX (linked on the MLI Select page),
  imported with
  `python scripts/import_median_renter_income.py FILE.xlsx [--year YYYY]`. It's
  stored as the `median_renter_income` app_data doc with its file name and data year.
  Nothing is hardcoded. Markets are matched at the **exact** level (the city is a
  centre in the file), then the **comparable centre** (the city's parent CMA/CA, from
  the StatCan crosswalk), then **provincial**. The level is recorded on every result.

## Steps

**A · Affordability.** A unit is affordable when its monthly rent is at or below
median renter income × 0.30 ÷ 12. The share of affordable units gives the points:
80% or more → 100 pts, 60% or more → 70 pts, 40% or more → 50 pts, otherwise MLI
Standard. Tier terms are 95% LTV / 50 yr, 95% / 45 yr, 85% / 40 yr and 85% / 40 yr.

- No income data, or a unit type with no rent: the tier is `UNVERIFIABLE` and the
  listing runs at MLI Standard.
- Vacant units: the tier is reported both ways (counted as affordable / not
  affordable). Financing uses the *not affordable* case. The rented units are assumed
  to share the building's affordable mix, since the data doesn't say which bedroom
  types are vacant.
- Every Select result carries `AFFORDABILITY_COMMITMENT_10YR`.

**B · Normalized NOI.**
- Gross = resolved rent + other income. Vacancy is 3% of gross.
- If the ad itemizes expenses: those expenses, plus property tax from the listing
  when the ad doesn't list one, plus any of management (5% of EGI), replacement
  reserve ($500/unit) and repairs & maintenance ($1,000/unit) the ad leaves out.
- Otherwise: 40% of EGI, flagged `ESTIMATED_EXPENSES`. Property tax alone doesn't
  count as an expense statement, because the ratio already covers it.
- The ad's NOI and cap rate are shown next to the normalized figures.

**C · Maximum loan** = the lowest of:
1. tier LTV × price
2. tier LTV × lending value (normalized NOI ÷ lending cap rate: 7% default,
   per-market overrides in `lending_cap_rate.by_market`)
3. the DCR limit (normalized NOI ÷ debt service = 1.10 at the tier amortization and
   the 4.75% underwriting rate, semi-annual compounding)
4. borrower net worth ÷ 0.25 (default net worth $500,000 → $2M)

The premium is taken from CMHC's standard rental housing schedule ("All Other Loan
Purposes", effective 2025-05-13) at the loan's effective LTV. On top of that comes a
0.25% surcharge for every 5 years of amortization beyond 25, less the Select discount
(10% / 20% / 30% at 50 / 70 / 100 pts). Debt service is calculated on loan + premium.
The premium band and the DCR limit depend on each other, so they're iterated to a
fixed point.

**D · Cash.**
- Cash required = price − base loan + closing costs (3.5% of price).
- The maximum price is the highest price whose cash required stays within the cash
  cap ($100,000). It's found by bisection to $100, with the loan limits recomputed at
  each price.

## Final flag

| Flag | Meaning |
|---|---|
| `FITS_CASH_CAP` | Cash required at the asking price is within the cap |
| `OVER_CASH_CAP` | Over the cap, and an LTV or net-worth limit is the binding one |
| `FAILS_DCR` | Over the cap because the DCR limit binds (income can't carry the tier's leverage), or normalized NOI ≤ 0 |
| `UNVERIFIABLE` | The affordability tier can't be determined. Numbers are run at MLI Standard, and `cash_flag` holds the fit at those terms |

Listings skipped before screening: `NOT_ELIGIBLE` (under 5 units / not CMHC-eligible),
`NO_PRICE` (asking price below `min_valid_asking_price`, e.g. a $1 "call for price"),
`NO_RENT`.

**Bulk ranking:** `FITS_CASH_CAP` listings ordered by normalized cap rate, then max
affordable price. A second list shows `UNVERIFIABLE` listings that fit the cap at MLI
Standard terms.

## Differences from the scoring pipeline (on purpose)

- The app's $1M small-balance floor (sub-$1M loans → conventional) is a scoring
  convention and is **not** applied here.
- The scoring config caps acquisition LTV at 85% for both MLI programs. This screen
  uses CMHC's published existing-property tier terms (95% at 70 and 100 pts) instead.
- The flat 4.75% underwriting rate replaces the scoring path's live-rate + 2% stress
  bump.
