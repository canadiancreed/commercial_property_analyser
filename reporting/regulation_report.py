"""HTML report: Regulation Thresholds by Door Count.

Many Canadian rules switch on at a unit (door) count: residential vs commercial
lending at 5, CMHC MLI at 5, the GST/HST purpose-built rental rebate at 4,
Ontario's multi-residential tax class at 7, RentSafeTO at 10 units + 3 storeys,
Quebec's 6+-dwelling tax rate, and so on. This report tags every property with
the rules its door count (and floors / footprint / province / city) puts it
under, so you can see at a glance which listings carry which obligations.

The rule table (``RULES``) is plain data — threshold, jurisdiction, source link,
and a confidence level — researched November 2026. It is a screening aid, not
legal advice: thresholds change, and several depend on facts the app does not
store (self-contained units, construction start date, municipal by-laws).

Classification runs server-side (``classify``) and is embedded as JSON; the page
renders client-side with filters for status, province, rule and door count.
"""

import json as _json
import tempfile
import webbrowser
from datetime import datetime

_UNIT_KEYS = ("bachelor", "one_br", "two_br", "three_br", "four_br", "unknown")

# Types where residential units (doors) are part of the building.
_RESIDENTIAL_TYPES = {"multi-family", "mixed-use"}

# National / Ontario building code: Part 9 covers buildings of up to 3 storeys
# with a building area (footprint) up to 600 m². Anything larger is Part 3.
_PART9_MAX_STOREYS = 3
_PART9_MAX_FOOTPRINT_SQFT = 600 * 10.7639   # 600 m² ≈ 6,458 sq ft

# Door-count bands, cut at every threshold the rules use (3, 4, 5, 6, 7, 10).
BANDS = [("1–2", 1, 2), ("3", 3, 3), ("4", 4, 4), ("5", 5, 5), ("6", 6, 6),
         ("7–9", 7, 9), ("10+", 10, None)]

# Confidence levels shown on each rule.
VERIFIED   = "Verified"     # threshold confirmed on an official source
CONVENTION = "Convention"   # industry practice, varies by lender
VERIFY     = "Verify"       # partly sourced / depends on local facts

RULES = [
    {
        "id": "fin_commercial", "jurisdiction": "All provinces",
        "name": "Commercial (not residential) mortgage",
        "threshold": "5+ units",
        "summary": "1–4 units are financed as residential mortgages on your personal income; "
                   "5 or more are commercial loans underwritten on the building's NOI and DSCR, "
                   "with larger down payments. Some lenders draw the line at 7 (RBC treats 6 or "
                   "fewer as residential).",
        "confidence": CONVENTION,
        "source": "https://www.ratehub.ca/commercial-mortgages",
        "affects_score": True,   # changes financing terms → see analysis/rule_impact.py
    },
    {
        "id": "cmhc_mli", "jurisdiction": "Federal (CMHC)",
        "name": "CMHC MLI Standard / Select eligible",
        "threshold": "5+ residential units; mixed-use ≤ 30% non-residential",
        "summary": "CMHC multi-unit mortgage insurance needs at least 5 rental units, and "
                   "non-residential space can't exceed 30% of floor area or lending value. This "
                   "uses the app's own eligibility check (the same one that drives the MLI "
                   "Select score), so it already applies the 30% rule to mixed-use.",
        "confidence": VERIFIED,
        "source": "https://www.cmhc-schl.gc.ca/professionals/project-funding-and-mortgage-financing/"
                  "mortgage-loan-insurance/multi-unit-insurance/mliselect",
        "affects_score": True,   # changes financing terms → see analysis/rule_impact.py
    },
    {
        "id": "gst_pbrh", "jurisdiction": "Federal (CRA)",
        "name": "GST/HST purpose-built rental rebate — unit test met",
        "threshold": "4+ units with private kitchen, bath and living area",
        "summary": "The enhanced rebate (100% of the GST / federal HST portion) needs 4+ private "
                   "apartment units (or 10+ private rooms) with 90% held for long-term rental. It "
                   "only applies to new construction or a substantial renovation / conversion "
                   "begun between Sept 14 2023 and Dec 31 2030, so it matters if you plan to "
                   "build, convert or gut-renovate — not on a plain purchase.",
        "confidence": VERIFIED,
        "source": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/"
                  "gst-hst-businesses/gst-hst-rebates/purpose-built-rental-housing.html",
    },
    {
        "id": "bldg_part3", "jurisdiction": "All provinces (building code)",
        "name": "Building code Part 3 (not Part 9)",
        "threshold": "Over 3 storeys, or footprint over 600 m² (≈ 6,458 sq ft)",
        "summary": "Small buildings fall under Part 9 of the National / Ontario building codes; "
                   "bigger ones fall under Part 3, which brings stricter fire separation, "
                   "sprinkler and egress requirements and needs architects / engineers for any "
                   "renovation. Footprint here is estimated as total sq ft ÷ floors.",
        "confidence": VERIFY,
        "source": "https://nrc.canada.ca/en/certifications-evaluations-standards/codes-canada/"
                  "codes-canada-publications/national-building-code-canada-2020",
    },
    {
        "id": "on_multires_tax", "jurisdiction": "Ontario (MPAC)",
        "name": "Multi-residential property tax class",
        "threshold": "7+ self-contained units",
        "summary": "MPAC puts properties with 7 or more self-contained units (each with its own "
                   "kitchen, bathroom and entrance) in the multi-residential class, which most "
                   "municipalities tax at a higher rate than the residential class. Six units or "
                   "fewer stay residential.",
        "confidence": VERIFIED,
        "source": "https://mpac.ca/en/PropertyTypes/MultiResidentialPropertyAssessments",
    },
    {
        "id": "on_bill23", "jurisdiction": "Ontario (Planning Act)",
        "name": "Room to add units as-of-right (Bill 23)",
        "threshold": "Fewer than 3 units on an urban residential lot",
        "summary": "Bill 23 (2022) allows up to 3 residential units on a serviced urban "
                   "residential lot without a rezoning, and they're often exempt from "
                   "development charges. Properties tagged here have 1–2 units, so there may be "
                   "room to add a unit by right. Check the lot is serviced and zoned residential.",
        "confidence": VERIFY,
        "source": "https://ero.ontario.ca/node/9556",
    },
    {
        "id": "on_rentsafeto", "jurisdiction": "Toronto (by-law 354)",
        "name": "RentSafeTO registration & inspection",
        "threshold": "3+ storeys AND 10+ units",
        "summary": "Toronto rental apartment buildings with 3 or more storeys and 10 or more units "
                   "must register with RentSafeTO, pay a per-unit fee every year, and are "
                   "inspected and scored.",
        "confidence": VERIFIED,
        "source": "https://www.toronto.ca/community-people/housing-shelter/rental-housing-standards/"
                  "apartment-building-standards/rentsafeto-for-building-owners/rentsafeto-registration",
    },
    {
        "id": "qc_6plus", "jurisdiction": "Quebec (municipal tax)",
        "name": "6+ dwelling tax rate",
        "threshold": "6+ dwellings",
        "summary": "Quebec municipalities can tax buildings of 6 or more dwellings at their own "
                   "rate, separate from the base residential rate (a residential sub-category "
                   "since 2024). Whether it's higher or lower depends on the municipality.",
        "confidence": VERIFIED,
        "source": "https://cdn-contenu.quebec.ca/cdn-contenu/adm/min/affaires-municipales/"
                  "publications/finances_indicateurs_fiscalite/fiscalite/regime_impot_foncier.PDF",
    },
    {
        "id": "nl_4plus", "jurisdiction": "Newfoundland & Labrador (MAA)",
        "name": "Outside the MAA residential category",
        "threshold": "4+ units",
        "summary": "The Municipal Assessment Agency's residential category covers multi-unit "
                   "buildings of 3 units or less. Buildings with 4 or more units aren't listed "
                   "there, so they may be assessed and taxed at a different rate — confirm with "
                   "the municipality.",
        "confidence": VERIFY,
        "source": "https://maa.ca/assessments/the-assessment-process/",
    },
]

# Rules that apply to every rental regardless of door count — shown for context.
CONTEXT_RULES = [
    {"jurisdiction": "Ontario", "name": "Rent increase guideline",
     "text": "Applies to all units except those first occupied after Nov 15, 2018, which are "
             "exempt from the annual guideline.",
     "source": "https://www.ontario.ca/page/rent-increase-guideline"},
    {"jurisdiction": "New Brunswick", "name": "3% rent cap",
     "text": "Caps increases for sitting tenants at 3% (since Feb 1, 2025), regardless of "
             "building size. Rent can reset to market between tenants.",
     "source": "https://www.cbc.ca/news/canada/new-brunswick/new-brunswick-rent-cap-remains-1.7552279"},
    {"jurisdiction": "Nova Scotia", "name": "5% rent cap",
     "text": "Caps increases at 5% a year through Dec 31, 2027, for every tenancy under the "
             "Residential Tenancies Act.",
     "source": "https://www.novascotia.ca/residential-tenancies-program-legislative-changes"},
    {"jurisdiction": "Halifax", "name": "Residential rental registry",
     "text": "Every residential rental unit must be registered (By-law R-400) — no minimum "
             "building size.",
     "source": "https://www.halifax.ca/business/doing-business-halifax/residential-rental-registry"},
]

_RULE_BY_ID = {r["id"]: r for r in RULES}


def door_count(p: dict) -> int:
    """Total residential units (doors) from the stored unit mix."""
    um = p.get("unit_mix") or {}
    total = 0
    for k in _UNIT_KEYS:
        try:
            total += int(um.get(k) or 0)
        except (TypeError, ValueError):
            pass
    return total


def _floors(p: dict) -> int:
    for v in (p.get("floors"), (p.get("unit_mix") or {}).get("floors")):
        try:
            if v:
                return int(v)
        except (TypeError, ValueError):
            pass
    return 0


def band_of(units: int):
    for label, lo, hi in BANDS:
        if units >= lo and (hi is None or units <= hi):
            return label
    return None


def classify(p: dict) -> list:
    """Return [(rule_id, detail), ...] for every rule this property falls under."""
    units    = door_count(p)
    floors   = _floors(p)
    province = (p.get("province") or "").strip().upper()
    city     = (p.get("city") or "").strip().lower()
    ptype    = (p.get("property_type") or "").strip().lower()
    resi     = ptype in _RESIDENTIAL_TYPES and units > 0
    sqft     = p.get("total_sq_ft") or 0
    hits = []

    if resi and units >= 5:
        hits.append(("fin_commercial", f"{units} units ≥ 5"))
    if p.get("select_results") is not None:
        hits.append(("cmhc_mli", f"{units} residential units"))
    if resi and units >= 4:
        hits.append(("gst_pbrh", f"{units} units ≥ 4 (new build / conversion only)"))

    if floors > _PART9_MAX_STOREYS:
        hits.append(("bldg_part3", f"{floors} storeys > 3"))
    elif sqft and floors:
        footprint = sqft / floors
        if footprint > _PART9_MAX_FOOTPRINT_SQFT:
            hits.append(("bldg_part3",
                         f"est. footprint {footprint / 10.7639:,.0f} m² > 600 m²"))

    if province == "ON":
        if resi and units >= 7:
            hits.append(("on_multires_tax", f"{units} units ≥ 7"))
        if resi and units < 3:
            hits.append(("on_bill23", f"{units} unit{'s' if units != 1 else ''} → up to 3"))
        if city == "toronto" and resi and units >= 10 and floors >= 3:
            hits.append(("on_rentsafeto", f"{units} units, {floors} storeys"))
    elif province == "QC" and resi and units >= 6:
        hits.append(("qc_6plus", f"{units} dwellings ≥ 6"))
    elif province == "NL" and resi and units >= 4:
        hits.append(("nl_4plus", f"{units} units ≥ 4"))

    return hits


def regulation_tags(p: dict, impacts: dict = None) -> list:
    """The rules this property falls under, with display text — for other reports
    (e.g. the Investment Report detail popup). The tags themselves never feed the
    score; ``impacts`` (from analysis.rule_impact.rule_impacts) adds the score the
    property would have without each rule that does change its financing."""
    impacts = impacts or {}
    tags = []
    for rule_id, detail in classify(p):
        tag = {
            "name":         _RULE_BY_ID[rule_id]["name"],
            "jurisdiction": _RULE_BY_ID[rule_id]["jurisdiction"],
            "detail":       detail,
            "confidence":   _RULE_BY_ID[rule_id]["confidence"],
            "source":       _RULE_BY_ID[rule_id]["source"],
        }
        if rule_id in impacts:
            tag["score_without"] = impacts[rule_id]["score_without"]
            tag["delta"]         = impacts[rule_id]["delta"]
        tags.append(tag)
    return tags


def _rule_applies_in(rule_id: str, province: str, city: str) -> bool:
    """Whether a rule can apply at all in this location (for 'eligible' counts)."""
    if rule_id.startswith("on_rentsafeto"):
        return province == "ON" and city == "toronto"
    if rule_id.startswith("on_"):
        return province == "ON"
    if rule_id.startswith("qc_"):
        return province == "QC"
    if rule_id.startswith("nl_"):
        return province == "NL"
    return True


class RegulationReportGenerator:
    """Renders the door-count regulation report as a standalone, interactive file."""

    def build_rows(self, props: list, scoring: dict = None) -> list:
        """``scoring`` (optional, from analysis.rule_impact.portfolio_scoring) maps
        (address, listing_date) → {"score", "impacts"}; without it the report shows
        no score columns."""
        scoring = scoring or {}
        rows = []
        for p in props:
            sc     = scoring.get((p.get("address") or "", p.get("listing_date") or ""), {})
            units  = door_count(p)
            asking = p.get("asking_price") or 0
            hits   = classify(p)
            prov   = (p.get("province") or "").strip().upper()
            city   = (p.get("city") or "").strip().lower()
            rows.append({
                "address":  p.get("address") or "—",
                "city":     p.get("city") or "",
                "province": (p.get("province") or "").strip().upper(),
                "type":     p.get("property_type") or "—",
                "status":   (p.get("status") or "").strip().lower(),
                "asking":   asking,
                "units":    units,
                "floors":   _floors(p),
                "band":     band_of(units),
                "ppd":      round(asking / units) if units and asking else None,
                "rules":    [h[0] for h in hits],
                "details":  {h[0]: h[1] for h in hits},
                # Rules that exist at all where this property is (the "of N" count).
                "applicable": [r["id"] for r in RULES
                               if _rule_applies_in(r["id"], prov, city)],
                "score":    sc.get("score"),
                "impacts":  sc.get("impacts") or {},
            })
        return rows

    def render(self, props: list, scoring: dict = None) -> str:
        rows  = self.build_rows(props, scoring)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        payload = _json.dumps({
            "rows": rows, "rules": RULES, "context": CONTEXT_RULES,
            "bands": [b[0] for b in BANDS], "has_scores": bool(scoring),
        })

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Regulation Thresholds by Door Count</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=DM+Mono:wght@400;500&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet">
<style>
  :root {{
    --ink:   #0f0f0f;
    --paper: #f5f0e8;
    --cream: #ede8dc;
    --rule:  #c8bfaa;
    --gold:  #b8960c;
    --green: #2d6a4f;
    --red:   #8b1a1a;
    --amber: #c17f24;
    --muted: #6b6355;
    --mono:  'DM Mono', monospace;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: var(--paper); color: var(--ink); font-family: 'DM Sans', sans-serif; font-size: 14px; line-height: 1.5; }}
  header {{ background: var(--cream); border-bottom: 3px double var(--rule); padding: 2rem 2.5rem 1.5rem; }}
  header h1 {{ font-family: 'DM Serif Display', serif; font-size: 2.4rem; letter-spacing: -0.02em; line-height: 1; }}
  header h1 em {{ font-style: italic; color: var(--gold); }}
  .header-meta {{ font-family: var(--mono); font-size: 11px; color: var(--muted); margin-top: 0.4rem; letter-spacing: 0.08em; text-transform: uppercase; }}
  .note {{ font-family: var(--mono); font-size: 11.5px; color: var(--muted); margin-top: 0.8rem; line-height: 1.6; max-width: 90ch; border-left: 3px solid var(--gold); padding-left: 0.7rem; }}
  .filters {{ display: flex; flex-wrap: wrap; gap: 1rem; align-items: flex-end; margin-top: 1rem; }}
  .filter-group {{ display: flex; flex-direction: column; gap: 0.25rem; }}
  .filter-group label {{ font-family: var(--mono); font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }}
  .filter-group input, .filter-group select {{ font-family: var(--mono); font-size: 13px; width: 150px; padding: 0.35rem 0.55rem; border: 1px solid var(--rule); border-radius: 2px; background: var(--paper); color: var(--ink); }}
  .filter-group select.wide {{ width: 300px; }}
  .filter-group input.narrow {{ width: 80px; }}
  .filter-group input:focus, .filter-group select:focus {{ outline: none; border-color: var(--gold); }}
  .filters button {{ font-family: var(--mono); font-size: 11px; text-transform: uppercase; letter-spacing: 0.07em; padding: 0.4rem 1rem; cursor: pointer; border: none; border-radius: 2px; background: var(--ink); color: var(--paper); }}
  .filters button:hover {{ background: #333; }}
  .filters button.reset-btn {{ background: transparent; color: var(--muted); border: 1px solid var(--rule); }}
  .filters button.reset-btn:hover {{ color: var(--ink); border-color: var(--ink); }}
  .page-wrap {{ max-width: 1400px; margin: 0 auto; padding: 2rem 2.5rem; }}
  h2 {{ font-family: 'DM Serif Display', serif; font-size: 1.5rem; font-weight: 400; margin: 2rem 0 0.3rem; }}
  h2:first-child {{ margin-top: 0; }}
  .sub {{ font-size: 12.5px; color: var(--muted); margin-bottom: 0.8rem; max-width: 95ch; }}
  .count {{ font-family: var(--mono); font-size: 11px; color: var(--muted); margin-bottom: 0.8rem; letter-spacing: 0.04em; }}
  table {{ width: 100%; border-collapse: collapse; background: var(--cream); font-size: 13px; }}
  th, td {{ padding: 0.55rem 0.6rem; border-bottom: 1px solid var(--rule); text-align: right; vertical-align: top; }}
  th {{ font-family: var(--mono); font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); user-select: none; white-space: nowrap; }}
  #tbl th {{ cursor: pointer; }}
  #tbl th:hover {{ color: var(--ink); }}
  th.sort-asc::after  {{ content: ' \\25B2'; font-size: 9px; }}
  th.sort-desc::after {{ content: ' \\25BC'; font-size: 9px; }}
  td.l, th.l {{ text-align: left; }}
  td.num {{ font-family: var(--mono); white-space: nowrap; }}
  td.addr {{ font-weight: 500; }}
  td.muted {{ color: var(--muted); }}
  tr:hover td {{ background: #fffdf5; }}
  .empty {{ text-align: center; color: var(--muted); padding: 2rem; }}
  .rule-row {{ cursor: pointer; }}
  .rule-row.active td {{ background: #fff6d6; }}
  .rule-name {{ font-weight: 500; }}
  .rule-sum {{ font-size: 12px; color: var(--muted); margin-top: 0.2rem; max-width: 70ch; }}
  .conf {{ font-family: var(--mono); font-size: 10px; text-transform: uppercase; letter-spacing: 0.05em; padding: 0.1rem 0.4rem; border-radius: 2px; white-space: nowrap; }}
  .conf-Verified   {{ background: #dcebe1; color: var(--green); }}
  .conf-Convention {{ background: #f3e5c9; color: var(--amber); }}
  .conf-Verify     {{ background: #f1d9d9; color: var(--red); }}
  a {{ color: var(--ink); }}
  .chip {{ display: inline-block; font-family: var(--mono); font-size: 10.5px; padding: 0.1rem 0.45rem; margin: 0.1rem 0.25rem 0.1rem 0; border: 1px solid var(--rule); border-radius: 2px; background: var(--paper); white-space: nowrap; }}
  .chip b {{ font-weight: 500; }}
  .bandgrid td.zero {{ color: var(--rule); }}
  .bandgrid th:first-child, .bandgrid td:first-child {{ text-align: left; }}
  .up   {{ color: var(--green); }}   /* the rule adds points (score falls without it) */
  .down {{ color: var(--red); }}     /* the rule costs points (score rises without it) */
  body.no-scores .score-col {{ display: none; }}
  .context li {{ margin: 0.35rem 0 0.35rem 1.2rem; font-size: 13px; }}
  .context li span {{ color: var(--muted); }}
</style>
</head>
<body>
<header>
  <h1>Regulation <em>Thresholds</em></h1>
  <div class="header-meta">Door-count rules · {len(rows)} properties · {stamp}</div>
  <div class="note">Tags each property with the Canadian rules its unit (door) count puts it under —
  plus floors, footprint, province and city where a rule needs them. Screening aid, not legal advice:
  thresholds were researched Nov 2026 and several depend on facts the app doesn't store
  (self-contained units, construction dates, local by-laws). Rules marked <b>Verify</b> are partly sourced.
  Click a rule to filter the property list to it.</div>
  <div class="filters">
    <div class="filter-group">
      <label>Status</label>
      <select id="f-status">
        <option value="active">Active</option>
        <option value="">All (active + sold)</option>
        <option value="inactive">Sold</option>
      </select>
    </div>
    <div class="filter-group">
      <label>Province</label>
      <select id="f-prov"><option value="">All</option></select>
    </div>
    <div class="filter-group">
      <label>Rule</label>
      <select id="f-rule" class="wide"><option value="">Any (or none)</option><option value="__any">Falls under at least one rule</option></select>
    </div>
    <div class="filter-group">
      <label>Min doors</label>
      <input type="number" id="f-min" class="narrow" min="0" placeholder="any">
    </div>
    <div class="filter-group">
      <label>Max doors</label>
      <input type="number" id="f-max" class="narrow" min="0" placeholder="any">
    </div>
    <button onclick="applyFilters()">Apply</button>
    <button class="reset-btn" onclick="resetFilters()">Reset</button>
  </div>
</header>
<div class="page-wrap">
  <h2>Rules</h2>
  <div class="sub">How many properties (with the status / province / door filters above) fall under each rule.
  "Of" is the number of properties in a place where the rule exists at all.
  <span class="score-col">Only the two financing rules change the score. "Score effect if removed" is how the score would
  move if the rule didn't apply (property re-analysed with that rule switched off, everything else unchanged):
  <span class="down">red</span> = the rule costs the property points, <span class="up">green</span> = it adds points.</span></div>
  <table id="rules">
    <thead><tr>
      <th class="l">Rule</th><th class="l">Jurisdiction</th><th class="l">Threshold</th>
      <th>Properties</th><th class="score-col">Score effect if removed</th><th class="l">Confidence</th><th class="l">Source</th>
    </tr></thead>
    <tbody id="rules-body"></tbody>
  </table>

  <h2>Door-count bands</h2>
  <div class="sub">Properties by number of residential units, split at every threshold above (3, 4, 5, 6, 7, 10).
  Retail, office, industrial and hotel listings with no units recorded are counted under "None".</div>
  <table class="bandgrid">
    <thead id="band-head"></thead>
    <tbody id="band-body"></tbody>
  </table>

  <h2>Properties</h2>
  <div class="count" id="count"></div>
  <table id="tbl">
    <thead>
      <tr>
        <th class="l" data-col="address" onclick="sortBy('address',this)">Address</th>
        <th class="l" data-col="city"    onclick="sortBy('city',this)">City</th>
        <th class="l" data-col="province" onclick="sortBy('province',this)">Prov</th>
        <th class="l" data-col="type"    onclick="sortBy('type',this)">Type</th>
        <th class="score-col" data-col="score" onclick="sortBy('score',this)">Score</th>
        <th data-col="units"  onclick="sortBy('units',this)" class="sort-desc">Doors</th>
        <th data-col="floors" onclick="sortBy('floors',this)">Floors</th>
        <th data-col="asking" onclick="sortBy('asking',this)">Price</th>
        <th data-col="ppd"    onclick="sortBy('ppd',this)">Price / Door</th>
        <th class="l" data-col="nrules" onclick="sortBy('nrules',this)">Rules that apply</th>
      </tr>
    </thead>
    <tbody id="tbody"></tbody>
  </table>

  <h2>Rules with no door threshold</h2>
  <div class="sub">These apply to every rental in the jurisdiction regardless of size, so they don't tag individual properties.</div>
  <ul class="context" id="context"></ul>
</div>

<script>
const P = {payload};
const DATA = P.rows;
DATA.forEach(r => r.nrules = r.rules.length);
const RULES = P.rules;
const RULE = Object.fromEntries(RULES.map(r => [r.id, r]));
let sortCol = 'units', sortDir = -1;
let F = {{ status: 'active', prov: '', rule: '', min: null, max: null }};

function esc(s) {{
  return String(s == null ? '' : s).replace(/[&<>"]/g, c =>
    ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]);
}}
function fmtMoney(n) {{ return (n == null || isNaN(n) || n === 0) ? '\\u2014' : '$' + Math.round(n).toLocaleString('en-CA'); }}

// Where a rule exists at all (for the "of N" denominator) — decided server-side
// by _rule_applies_in().
function ruleExistsFor(id, r) {{ return r.applicable.includes(id); }}

// Status / province / door filters (everything except the rule filter).
function baseRows() {{
  return DATA.filter(r => {{
    if (F.status && r.status !== F.status) return false;
    if (F.prov && r.province !== F.prov) return false;
    if (F.min != null && r.units < F.min) return false;
    if (F.max != null && r.units > F.max) return false;
    return true;
  }});
}}
function passesRule(r) {{
  if (!F.rule) return true;
  if (F.rule === '__any') return r.rules.length > 0;
  return r.rules.includes(F.rule);
}}

function initControls() {{
  if (!P.has_scores) document.body.classList.add('no-scores');
  const provs = [...new Set(DATA.map(r => r.province).filter(Boolean))].sort();
  const ps = document.getElementById('f-prov');
  provs.forEach(p => ps.insertAdjacentHTML('beforeend', `<option value="${{esc(p)}}">${{esc(p)}}</option>`));
  const rs = document.getElementById('f-rule');
  RULES.forEach(r => rs.insertAdjacentHTML('beforeend',
    `<option value="${{r.id}}">${{esc(r.name)}} (${{esc(r.jurisdiction)}})</option>`));
  document.getElementById('context').innerHTML = P.context.map(c =>
    `<li><b>${{esc(c.jurisdiction)}} — ${{esc(c.name)}}.</b> <span>${{esc(c.text)}}</span>
     <a href="${{esc(c.source)}}" target="_blank" rel="noopener">source</a></li>`).join('');
}}

function readControls() {{
  F.status = document.getElementById('f-status').value;
  F.prov   = document.getElementById('f-prov').value;
  F.rule   = document.getElementById('f-rule').value;
  const mn = document.getElementById('f-min').value.trim();
  const mx = document.getElementById('f-max').value.trim();
  F.min = mn !== '' ? parseInt(mn, 10) : null;
  F.max = mx !== '' ? parseInt(mx, 10) : null;
}}
function applyFilters() {{ readControls(); renderAll(); }}
function resetFilters() {{
  document.getElementById('f-status').value = 'active';
  ['f-prov','f-rule','f-min','f-max'].forEach(id => document.getElementById(id).value = '');
  readControls(); renderAll();
}}
function pickRule(id) {{
  const sel = document.getElementById('f-rule');
  sel.value = (F.rule === id) ? '' : id;
  readControls(); renderAll();
  document.getElementById('tbl').scrollIntoView({{ behavior: 'smooth' }});
}}

// Rules that change financing: the average and range of (score without − score)
// across the filtered properties under that rule. Display-only rules: none.
function fmtDelta(d) {{ return (d > 0 ? '+' : d < 0 ? '\\u2212' : '\\u00b1') + Math.abs(d).toFixed(1); }}
function deltaCls(d) {{ return d > 0 ? 'down' : d < 0 ? 'up' : ''; }}
function effectCell(rule, base) {{
  if (!rule.affects_score) return '<span style="color:var(--muted)">none</span>';
  const ds = base.map(r => r.impacts[rule.id]).filter(Boolean).map(i => i.delta);
  if (!ds.length) return '<span style="color:var(--muted)">\\u2014</span>';
  const avg = ds.reduce((a, b) => a + b, 0) / ds.length;
  const moved = ds.filter(d => Math.abs(d) >= 0.1).length;
  return `<span class="${{deltaCls(avg)}}">avg ${{fmtDelta(avg)}}</span>
    <div class="rule-sum" style="text-align:right">${{moved}} of ${{ds.length}} move · ${{fmtDelta(Math.min(...ds))}} to ${{fmtDelta(Math.max(...ds))}}</div>`;
}}

function renderRules(base) {{
  document.getElementById('rules-body').innerHTML = RULES.map(rule => {{
    const pool = base.filter(r => ruleExistsFor(rule.id, r));
    const hit  = pool.filter(r => r.rules.includes(rule.id)).length;
    return `<tr class="rule-row${{F.rule === rule.id ? ' active' : ''}}" onclick="pickRule('${{rule.id}}')">
      <td class="l"><div class="rule-name">${{esc(rule.name)}}</div><div class="rule-sum">${{esc(rule.summary)}}</div></td>
      <td class="l">${{esc(rule.jurisdiction)}}</td>
      <td class="l">${{esc(rule.threshold)}}</td>
      <td class="num">${{hit}} <span style="color:var(--muted)">of ${{pool.length}}</span></td>
      <td class="num score-col">${{effectCell(rule, base)}}</td>
      <td class="l"><span class="conf conf-${{rule.confidence}}">${{esc(rule.confidence)}}</span></td>
      <td class="l"><a href="${{esc(rule.source)}}" target="_blank" rel="noopener" onclick="event.stopPropagation()">source</a></td>
    </tr>`;
  }}).join('');
}}

function renderBands(base) {{
  const cols = ['None', ...P.bands];
  const provs = [...new Set(base.map(r => r.province).filter(Boolean))].sort();
  const keyOf = r => r.units > 0 ? r.band : 'None';
  document.getElementById('band-head').innerHTML =
    `<tr><th>Province</th>${{cols.map(c => `<th>${{c}}</th>`).join('')}}<th>Total</th></tr>`;
  const line = (label, rows) => {{
    const counts = Object.fromEntries(cols.map(c => [c, 0]));
    rows.forEach(r => counts[keyOf(r)]++);
    return `<tr><td>${{label}}</td>${{cols.map(c =>
      `<td class="num${{counts[c] ? '' : ' zero'}}">${{counts[c]}}</td>`).join('')}}<td class="num"><b>${{rows.length}}</b></td></tr>`;
  }};
  document.getElementById('band-body').innerHTML =
    provs.map(p => line(esc(p), base.filter(r => r.province === p))).join('') +
    (provs.length > 1 ? line('<b>All</b>', base) : '');
}}

function sortBy(col, th) {{
  if (sortCol === col) sortDir *= -1;
  else {{ sortCol = col; sortDir = ['address','city','province','type'].includes(col) ? 1 : -1; }}
  document.querySelectorAll('#tbl th').forEach(h => h.classList.remove('sort-asc', 'sort-desc'));
  th.classList.add(sortDir === 1 ? 'sort-asc' : 'sort-desc');
  renderTable(baseRows());
}}

function renderTable(base) {{
  const rows = base.filter(passesRule);
  rows.sort((a, b) => {{
    let av = a[sortCol], bv = b[sortCol];
    if (av == null) av = sortDir < 0 ? -Infinity : Infinity;
    if (bv == null) bv = sortDir < 0 ? -Infinity : Infinity;
    if (typeof av === 'string' || typeof bv === 'string')
      return String(av).localeCompare(String(bv)) * sortDir;
    return (av - bv) * sortDir;
  }});
  document.getElementById('tbody').innerHTML = rows.length ? rows.map(r => `
    <tr>
      <td class="l addr">${{esc(r.address)}}</td>
      <td class="l">${{esc(r.city)}}</td>
      <td class="l">${{esc(r.province)}}</td>
      <td class="l">${{esc(r.type)}}</td>
      <td class="num score-col">${{r.score != null ? r.score.toFixed(1) : '\\u2014'}}</td>
      <td class="num">${{r.units || '\\u2014'}}</td>
      <td class="num">${{r.floors || '\\u2014'}}</td>
      <td class="num">${{fmtMoney(r.asking)}}</td>
      <td class="num">${{fmtMoney(r.ppd)}}</td>
      <td class="l">${{r.rules.length ? r.rules.map(id => {{
        const im = r.impacts[id];
        const sc = im ? ` <span class="${{deltaCls(im.delta)}}">\\u2192 ${{im.score_without.toFixed(1)}} without (${{fmtDelta(im.delta)}})</span>` : '';
        return `<span class="chip" title="${{esc(RULE[id].jurisdiction)}}: ${{esc(r.details[id])}}"><b>${{esc(RULE[id].name)}}</b>${{sc}}</span>`;
      }}).join('')
        : '<span style="color:var(--muted)">\\u2014</span>'}}</td>
    </tr>`).join('') : `<tr><td colspan="${{P.has_scores ? 10 : 9}}" class="empty">No properties match the filters.</td></tr>`;
  document.getElementById('count').textContent = rows.length + ' of ' + base.length + ' properties' +
    (base.length !== DATA.length ? ' (filtered from ' + DATA.length + ')' : '');
}}

function renderAll() {{
  const base = baseRows();
  renderRules(base);
  renderBands(base);
  renderTable(base);
}}

initControls();
renderAll();
</script>
</body>
</html>"""

    def open_in_browser(self, props: list, scoring: dict = None):
        """Build the report and open it in the default browser."""
        html_str = self.render(props, scoring)
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".html", delete=False,
            prefix="regulation_thresholds_", encoding="utf-8"
        )
        tmp.write(html_str)
        tmp.close()
        webbrowser.open(f"file://{tmp.name}")
        print(f"\n  Regulation thresholds report opened in browser.")
        print(f"  File saved to: {tmp.name}")
