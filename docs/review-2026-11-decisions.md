# Review decisions and work list — November 2026

Written 2026-11-21 after a full review of v5.7.2. Every number here was measured on the
**active, scored listings** in a copy of `db/properties.db` (558 listings; 556 where the two
unpriced `$1` listings are excluded). Inactive listings are historical records and were not
used.

Read Part 1 before re-opening any of these questions. Part 2 is the work that was agreed.

---

## Part 1 — Settled. Do not re-investigate.

### What the tool is for

A first scan: is a listing worth a detailed analysis, regardless of location or property
type. It is not a pricing or approval tool. These are by design and are not defects:

- Income is priced at the city-average rent. Verified rents will never be available.
- Commercial types (retail, office, industrial, hotel, retail-office) use a vacancy rate by
  property type. There is no regional commercial vacancy survey.
- A listing with no posted floor area gets 5,000 sq ft, and the owner flags it in the
  property's notes. Same for a listing with no property tax.
- Purchase closing costs and selling costs are left out. Adding 3% and 4% did not change
  the order of listings (rank agreement 0.9994; 99 of the top 100 unchanged).

### The score works as a screen

| Score | Listings | Meet lender covenant | Pass +2% rate stress |
|---|---|---|---|
| 90+ | 89 | 100% | 99% |
| 75–90 | 30 | 100% | 53% |
| 50–75 | 90 | 87% | 23% |
| under 50 | 349 | 4% | 0% |

The cap rate, cash-on-cash and IRR ceilings are fine: 12–15% of listings sit above each one
and every listing above the cap-rate ceiling meets its covenant and passes the stress test.
Only the equity-multiple ramp is wrong (Part 2, item 2).

### The expense ratios include property tax

This was checked three ways. Do not re-derive it.

1. CMHC's own form for 5+ unit loans lists property taxes inside operating expenses and
   takes NOI after them
   ([request for certificate of insurance](https://assets.cmhc-schl.gc.ca/sites/cmhc/professional/project-funding-and-mortgage-financing/mortgage-loan-insurance/multi-unit-insurance/mliselect/request-certificate-of-insurance-multi-unit.pdf)).
2. The standard definition of commercial operating expenses includes property tax. The paid
   BOMA and REALPAC reports cited in `models/constants.py` were not opened, so their line
   items were not confirmed directly.
3. The data agrees. If the ratios excluded tax, total expenses would be 58% of income for
   office and 53% for retail — above the 50% and 48% ceilings in `EXPENSE_RATIO_RANGES`.

The entered property tax is **not** used in NOI today. Changing a listing's tax to zero or
to ten times its value leaves NOI, cap rate, debt coverage and score unchanged; only the
Tax Load row moves. The only reader is `analysis/metrics/pricing.py` (tax load).

| Type | Ratio used today | Tax as share of income (median) | Left for everything else |
|---|---|---|---|
| Multi-family | 45% | 8.0% | 37% |
| Mixed-use | 40% | 9.6% | 30% |
| Retail | 38% | 15.2% | 23% |
| Office | 42% | 15.9% | 26% |
| Retail-office (13 listings) | 41% | 14.6% | 26% |
| Industrial (14 listings) | 33% | 11.5% | 21% |
| Hotel (5 listings) | 63% | 3.3% | 60% |

NNN listings are a separate case: the tenant pays the tax and the owner's ratio is 8%.

### CMHC

CMHC multi-unit insurance is residential only: a minimum of 5 units, and non-residential
space at most 30% of floor area or lending value; it covers existing buildings
([MLI Select](https://www.cmhc-schl.gc.ca/professionals/project-funding-and-mortgage-financing/mortgage-loan-insurance/multi-unit-insurance/mliselect)).
The app applies it to exactly that: 44 multi-family listings with 5+ units and 5 mixed-use
listings. No retail, office, industrial or hotel listing gets it. Owner's decision: where it
is valid, it is used. The routing stays.

### Hold period

25 years, on purpose (20 is the alternative). Do not reset it to 10.

### CELOC thresholds have no recorded basis

The 40 / 60 / 80 lines are in the first commit (2026-03-05) and have never changed. The
only note from that time is the words "CELOC Speed" in a list of metrics. No reasoning was
ever written down.

---

## Part 2 — Work list

### 1. Property tax as its own line (owner directive)

Expenses become `income × ex-tax ratio + the entered property tax`.

- Replace the ratios in `EXPENSE_RATIO_DEFAULTS` with ex-tax ratios. Starting values are
  the "left for everything else" column above. Shift `EXPENSE_RATIO_RANGES` to match.
- NNN: no change. Keep 8% and do not add the tax.
- No tax entered (25 active listings): fall back to today's full ratio and show a flag.
- Mixed-use: add the tax once for the building, after the two components are combined
  (`MixedUseComponents` in `analysis/metrics/income.py`).
- Tax is a fixed cost. The break-even-occupancy split (`fixed_expense_fraction`) needs to
  treat it as fixed.
- Do not subtract the tax on top of today's ratios. That counts it twice: median NOI falls
  16% and listings meeting covenant drop from 189 to 115.
- Expected result with ex-tax ratios: median NOI unchanged, individual listings move
  between −15% and +9%, listings meeting covenant go from 189 to 178 (of 513).
- Done when a listing's tax changes its NOI, and the totals above are reproduced.

### 2. Equity multiple on a separate 10-year basis

Industry practice quotes the multiple over a 5–10 year hold. The 1.0–3.0 ramp and the
1.2x / 1.5x / 2.0x grade lines are right for that and wrong at 25 years, where 98% of
listings are above the ceiling.

- Add a second pass of the returns engine at a 10-year hold: sale value from year-10 NOI,
  loan balance after 120 payments. Store it as its own row, labelled as 10-year.
- The scoring factor and the grade read that row. Ramp stays 1.0–3.0.
- IRR and the displayed long-hold multiple stay on the hold setting (20 or 25).
- A record analysed before this exists has no 10-year row: treat the factor as pending, the
  way Financing Robustness is, until re-analysis.
- Expected: factor median about 42 (it is 100 today), 9% of listings below 1.0x, 22% above
  3.0x; scores fall a median 6 points; order of listings almost unchanged (0.999).
- Stopgap with no code: Settings → Scoring → Equity Multiple ceiling 15.6 for a 25-year
  hold, 9.0 for a 20-year hold. It must be re-entered whenever the hold changes.

### 3. Solver — "What would make this a 100/100?"

Tested on all 551 active listings scoring under 99.5:

- Interest rate and down payment: no answer on any listing. The analysis uses the global
  financing settings and ignores the values the solver changes.
- Price and rent: an answer on about two thirds (347 and 354). Of those, 39% actually reach
  99.5 when applied, 86% land within one point, the worst lands at 89.5.
- No answer at all on 189 listings.

Causes: above a 10% cap rate the score is cut by up to 10%, so a 100 only exists while the
cap rate is between about 9% and 10.2%; the search assumes a lower price always scores
higher; answers are rounded after the search; the rent lever replaces the listing's
commercial and residential rents with a single figure, which changes how mixed-use is
treated.

- Remove the rate and down-payment levers, or make them act on the resolved financing.
- Search without assuming the score only rises; check the rounded answer still reaches the
  target; round price down and rent up.
- Raise rent by scaling the listing's own commercial and residential rents in proportion.
- Where no single change reaches 100, say so and show the best reachable score and the
  value that gives it.
- Done when, for every active listing, applying the returned value scores 99.5 or more, or
  the report states the best reachable score.

### 4. Hotel Seller Bleed

Hotel vacancy is zero in the formula, so every hotel shows `$0`.

- Add a provincial average hotel occupancy as a setting.
- Hotel bleed = monthly carrying cost × months on market × (provincial average − the
  hotel's occupancy), never below zero.
- Where the occupancy entered is the provincial figure, or none was entered, show the row
  flagged "no hotel-specific occupancy" instead of `$0`.
- Do not use `1 − occupancy` as vacancy. It gives $8,900 to $300,000 per hotel against
  medians of $300 to $6,300 for other types.

### 5. Decisions still with the owner

- **CELOC.** Purpose: show which properties are good for a commercial equity line of
  credit, to speed up portfolio expansion. The app already calculates how much more debt a
  property's income supports than its purchase mortgage (the Refi Headroom row). 95 of 556
  listings have it. The CELOC grade agrees at the top (12 of 13 FAST or POSSIBLE have
  headroom) but 50 listings graded NO CELOC have it too, 30 of them at 10% or more of the
  price. Option: grade CELOC from Refi Headroom. Headroom is not calculated for 1–4 unit
  residential (142 listings).
- **Seller Bleed grade.** The intent is that a longer listing grades better. It does for
  office (14 of 16 listed over 180 days are FAIR or GOOD) and mixed-use (48 of 58 over a
  year). It does not for multi-family: 5 of 220 are FAIR or GOOD, because at a median $162
  a month it takes 31 months to reach the $5,000 line. Option: grade bleed relative to the
  asking price instead of in fixed dollars.

### 6. Data to correct

- 72 Colborne St, Goderich (MLS X13828080): property tax entered as $670,273 on a
  $1,110,000 asking price.
- 359-363 Bank St and 84-96 Hinton Ave N, Ottawa: unpriced, entered at $1 and flagged in
  notes. Both score 90 and sit in the top band and at the top of CELOC.

### 7. Verified earlier, not yet discussed

- The Exit cap rate and Market cap rate fields on the form are not saved and not read back
  (`to_record`, `record_to_prop`), so they apply to the first save only.
- The equity multiple counts only the positive years. On listings with money-losing years
  it overstates the multiple.

---

## Part 3 — Delisting and the top score band (3 December 2026)

Question: listings that go offline on realtor.ca average a score of 30–50, when a good deal
should be 80–100. Is the scoring wrong?

### Delisting is unrelated to the score

538 scored listings were on the market on 8 November (when status dates began). 77 went
offline by 3 December. Leaving out the 32 recorded in the 3 December sweep gives the same
picture (45 offline, mean score 47.8 against 47.3 for the rest).

| | Mean score |
|---|---|
| Went offline | 48.1 |
| Still active | 47.5 |

| Score | Listings | Went offline |
|---|---|---|
| 0–30 | 182 | 8% |
| 30–50 | 154 | 22% |
| 50–75 | 84 | 17% |
| 75+ | 118 | 12% |

- Delisted listings average 30–50 because all listings do.
- A listing priced at the going cap rate for these towns (about 5.5%) scores about 40. The
  score measures the return to a buyer at asking; a market-priced listing is not a strong
  return, and market-priced listings are the ones that move.
- What does separate them: asking price (20% offline under $1.3M, 4% over) and type
  (multi-family 19%, office and industrial 0 of 43).
- About a third of listings aged 165–195 days went offline, against 14% overall. That is
  consistent with six-month listing agreements expiring.
- "Offline" is not "sold". Sold, expired and relisted are not told apart in the data.

### Why the 90+ listings are not being bought

They sit as long as every other band: median 118 days, 39% over 180 days. The 33 active
listings scoring 90+ and listed over 180 days look like this, against the 30–75 band:

| | 90+, over 180 days | Score 30–75 |
|---|---|---|
| Commercial or mixed-use | 94% | 58% |
| Price per sq ft | $100 | $197 |
| Estimated rent as % of price | 19.8% | 10.8% |
| Price against the city median for its type | 0.85× | 1.0× |
| Had a price cut (median cut) | 70% (13.9%) | 38% (9.1%) |
| Thin market | 36% | 23% |
| City population | 21,000 | 55,000 |

Within mixed-use, the 90+ buildings are the same size as the 30–75 ones (about 6,000 sq ft)
at roughly half the price, with nearly the same income assumed. Within multi-family the
90+ listings are $97,000 a unit against $183,000, again with nearly the same rent assumed.
The top band is, in practice, "priced far below the local norm".

Six of the longest-sitting were checked against their public listings:

| Listing | What the listing says |
|---|---|
| 26 King St E, Brockville | Former Giant Tiger store, open floor and upper warehouse space; relisted from $1,099,000 down to $599,000 |
| 40 Lindsay St S, Lindsay | "Vacant office building"; $1,449,000 → $995,000 → $888,888 |
| 253 Duckworth St, St. John's | Main level vacant; $499,000 → $399,000 |
| 109 Pembroke St W, Pembroke | Fully rented; $349,000 → $319,000 → $299,000 → $275,000 |
| 18 Market St N, Smiths Falls | Fully rented, 100+ years old; relisted at $469,000 |
| 1028 2nd Ave E, Owen Sound | Sold together with 1024; occupancy not stated |

- Three of the six are vacant or part vacant. The analysis prices their whole floor area
  at the city rent.
- All six have been relisted under new MLS numbers at lower prices. A relisting does not
  link to the earlier record, so time on market is understated and an expiry looks the
  same as a sale.

What the score does not see is occupancy. A 90+ on these still means "worth a look" — a
vacant building at half the local price can be a real opportunity — but the return shown
assumes it is already full at the city rent.

### What could be flagged from listing data alone

No verified rents are needed for any of these:

- Price per sq ft (or per unit) below about 60% of the city median for the type: 32–43% of
  90+ listings, 6% of the 30–75 band.
- The word "vacant" in the listing text.
- Several price cuts, or a long time on market.
- The same address appearing again under a new MLS number.

### Data to correct

- `1 SAMPLE St`, Toronto (MLS X12345) is a test record in the live data. It scores 91.
