"""
What each portfolio report shows in the desktop app, as plain data — no HTML, no UI toolkit.

poc_nicegui/report_ui.py draws these with the app's own grid, tiles and cards. The rows come
from the same builders the terminal menu's HTML pages use, so both show the same numbers.

A table report is a dict: ``subtitle``, ``notes``, ``filters``, ``columns``, ``rows``, ``sort``
(field, "asc" / "desc") and ``noun`` ("active deals", for the "12 of 40 …" count). Each row
may carry ``_tone`` = {field: good / fair / poor}, which colours that cell.
"""
import math

from analysis.vacancy_resolver import attribution_string
from reporting.benchmark_report import BenchmarkReportGenerator, _MATERIAL_PCT
from reporting.deal_watchlist_report import DEFAULT_MIN_SCORE, DealWatchlistReportGenerator
from reporting.negotiation_report import NegotiationReportGenerator
from reporting.price_drop_report import PriceDropReportGenerator
from reporting.property_detail import _line, money, ramp_tone, score_grade
from reporting.regulation_report import BANDS, CONTEXT_RULES, RULES, RegulationReportGenerator
from reporting.vacancy_report import OCCUPANCY_LEVELS, VacancyReportGenerator


# ── building blocks ───────────────────────────────────────────────────────────

def col(field, label, fmt="text", **extra) -> dict:
    return {"field": field, "label": label, "fmt": fmt, **extra}


def _filter(key, label, kind, field=None, options=None, value=None) -> dict:
    """kind: min / max (number), is (pick one), or any kind a report handles itself."""
    return {"key": key, "label": label, "kind": kind, "field": field or key,
            "options": options, "value": value}


def _clean(v):
    return None if isinstance(v, float) and not math.isfinite(v) else v


def band(v, good, fair) -> str:
    """good at or above ``good``, fair at or above ``fair``, else poor; "" for no value."""
    v = _clean(v)
    return "" if v is None else "good" if v >= good else "fair" if v >= fair else "poor"


def _sign(v) -> str:
    return "" if not v else "good" if v > 0 else "poor"


def _rows(deals, tones) -> list:
    """Copies of ``deals`` with unusable numbers blanked and each cell's tone worked out."""
    out = []
    for d in deals:
        row = {k: _clean(v) for k, v in d.items()}
        row["_tone"] = {f: t for f, fn in tones.items() if (t := fn(row))}
        out.append(row)
    return out


def matches(row, filters, values) -> bool:
    for f in filters:
        want = values.get(f["key"])
        if want in (None, ""):
            continue
        have = row.get(f["field"])
        if f["kind"] == "min" and (have is None or have < want):
            return False
        if f["kind"] == "max" and (have is None or have > want):
            return False
        if f["kind"] == "is" and str(have or "").lower() != str(want).lower():
            return False
        if f["kind"] == "cash_positive_at" and not (row.get(f"cf{want}") or 0) >= 0:
            return False
    return True


def filter_rows(view, values) -> list:
    return [r for r in view["rows"] if matches(r, view["filters"], values)]


def initial_values(filters) -> dict:
    return {f["key"]: f["value"] for f in filters}


def _options(rows, field) -> dict:
    return {v: v for v in sorted({r.get(field) for r in rows if r.get(field)} - {"—"})}


_PLACE = [col("address", "Address", wide=True), col("city", "City"), col("type", "Type")]
_score = {"score": lambda r: band(r["score"], 55, 35)}
_cap = {"cap_rate": lambda r: band(r["cap_rate"], 7.5, 5.5)}
_STATUS = {"active": "Active", "inactive": "Inactive"}


# ── table reports ─────────────────────────────────────────────────────────────

def investment(rows) -> dict:
    deals = []
    for r in rows:
        sqft, asking = r["sqft"] or 0, r["asking"] or 0
        grade = score_grade(r["score"])[0]
        if r["robustness_pending"] and r["score"] is not None:
            grade += " · re-analysis pending"
        scored = r["score"] is not None
        deals.append({
            "address": r["address"], "city": r["city"], "province": r["province"],
            "type": r["type"], "status": r["status"], "asking": asking, "score": r["score"],
            "grade": grade, **{k: r[k] if scored else None for k in
                               ("cap_rate", "coc", "irr", "em", "dscr", "cf_annual")},
            "price_drop": r["price_drop"], "sqft": sqft or None,
            "psf": asking / sqft if sqft and asking else None,
            "construction": r["construction"] or None, "dom": r["dom"],
            "distance": (f"{r['dist_km']} km to {r['dist_centre'] or 'centre'}"
                         if r["dist_km"] is not None else ""),
            "select_score": r["select_score"] if r["mli_eligible"] else None,
            "mls": r["mls"], "notes": r["notes"],
            "analysis": "scored" if scored else "partial", "_ramps": r["ramps"],
            "_addr": r["address"], "_ld": "" if r["listed"] in (None, "—") else r["listed"],
        })
    ramp = {f: (lambda r, f=f: ramp_tone(f, r[f], r["_ramps"]))
            for f in ("cap_rate", "coc", "irr", "em", "dscr")}
    out = _rows(deals, {
        "score": lambda r: score_grade(r["score"])[1], **ramp,
        "cf_annual": lambda r: ramp_tone(
            "cf_pct", r["cf_annual"] / r["asking"] * 100
            if r["asking"] and r["cf_annual"] is not None else None, r["_ramps"])})
    for r in out:
        del r["_ramps"]
    return {
        "subtitle": "Every listing with its score and returns",
        "notes": ["Click a property for its detailed report."],
        "filters": [
            _filter("province", "Province", "is", options=_options(out, "province")),
            _filter("city", "City", "is", options=_options(out, "city")),
            _filter("type", "Type", "is", options=_options(out, "type")),
            _filter("status", "Status", "is", options=_STATUS),
            _filter("price_min", "Min price", "min", "asking"),
            _filter("price_max", "Max price", "max", "asking"),
            _filter("analysis", "Analysis", "is",
                    options={"scored": "Scored", "partial": "Partial only"})],
        "columns": [*_PLACE, col("province", "Prov"), col("status", "Status"),
                    col("asking", "Asking", "money"), col("score", "Score", "score"),
                    col("grade", "Grade"), col("cap_rate", "Cap rate", "pct2"),
                    col("coc", "CoCR", "pct2"), col("irr", "IRR", "pct2"),
                    col("cf_annual", "Annual CF", "money"), col("dscr", "DSCR", "num2"),
                    col("em", "Equity ×", "times"), col("price_drop", "Price drop", "drop"),
                    col("dom", "Days listed", "days"), col("sqft", "Sq ft", "int"),
                    col("psf", "$/sq ft", "money"), col("construction", "Construction", "money"),
                    col("select_score", "MLI Select score", "num0"),
                    col("distance", "Distance"), col("mls", "MLS #"), col("notes", "Notes")],
        "rows": out, "sort": ("score", "desc"), "noun": "properties"}


def watchlist(rows) -> dict:
    out = _rows(DealWatchlistReportGenerator.build_deals(rows), {
        **_score, **_cap,
        "coc": lambda r: band(r["coc"], 10, 5), "irr": lambda r: band(r["irr"], 15, 10),
        "dscr": lambda r: band(r["dscr"], 1.5, 1.25),
        "cf_annual": lambda r: ("" if r["cf_annual"] is None else "poor" if r["cf_annual"] <= 0
                                else band(r["cf_annual"], 10000, 0)),
        "price_drop": lambda r: "good" if (r["price_drop"] or 0) > 0 else ""})
    return {
        "subtitle": "Active, scored listings you can still act on", "notes": [],
        "filters": [_filter("score", "Min score", "min", value=DEFAULT_MIN_SCORE),
                    _filter("cap_rate", "Min cap rate %", "min"),
                    _filter("price_drop", "Min price drop %", "min")],
        "columns": [*_PLACE, col("asking", "Price", "money"), col("score", "Score", "score"),
                    col("cap_rate", "Cap rate", "pct2"), col("coc", "CoCR", "pct2"),
                    col("irr", "IRR", "pct2"), col("cf_annual", "Annual CF", "money"),
                    col("dscr", "DSCR", "num2"), col("dom", "Days listed", "days"),
                    col("price_drop", "Price drop", "drop")],
        "rows": out, "sort": ("score", "desc"), "noun": "active deals"}


def negotiation(rows) -> dict:
    out = _rows(NegotiationReportGenerator.build_deals(rows),
                {**_score, **_cap, "room": lambda r: _sign(r["room"])})
    return {
        "subtitle": "What would take each active listing to 100",
        "notes": ["Each target is the one change that, on its own, would lift the listing to a "
                  "perfect score. A dash means that change alone cannot get there. Room is how "
                  "far the target price sits below today's asking."],
        "filters": [_filter("score", "Min score", "min"),
                    _filter("cap_rate", "Min cap rate %", "min"),
                    _filter("room", "Min room %", "min")],
        "columns": [*_PLACE, col("asking", "Asking", "money"), col("score", "Score", "score"),
                    col("cap_rate", "Cap rate", "pct2"), col("t_price", "Target price", "money"),
                    col("room", "Room", "room"), col("t_rent", "Target rent / yr", "money"),
                    col("t_rate", "Target rate", "frac2"), col("t_down", "Target down", "frac1")],
        "rows": out, "sort": ("score", "desc"), "noun": "active deals"}


def vacancy(rows) -> dict:
    levels = [str(int(round(o * 100))) for o in OCCUPANCY_LEVELS]
    tones = dict(_score)
    for lv in levels:
        tones[f"cap{lv}"] = lambda r, k=f"cap{lv}": band(r[k], 7, 5)
        tones[f"cf{lv}"] = lambda r, k=f"cf{lv}": "good" if r[k] >= 0 else "poor"
    notes = ["Cap rate and annual cash flow as occupancy falls. Debt payments stay the same; "
             "only net income drops. Red cash flow means the property loses money at that "
             "occupancy."]
    if attribution_string():
        notes.append(f"Vacancy figures: {attribution_string()}")
    return {
        "subtitle": "How much vacancy each property can absorb", "notes": notes,
        "filters": [_filter("score", "Min score", "min"),
                    _filter("positive_at", "Cash-flow positive at", "cash_positive_at",
                            options={lv: f"{lv}% occupancy" for lv in levels})],
        "columns": [*_PLACE, col("asking", "Price", "money"), col("score", "Score", "score")]
        + [c for lv in levels for c in (col(f"cap{lv}", f"Cap @ {lv}%", "pct1"),
                                        col(f"cf{lv}", f"CF @ {lv}%", "money"))],
        "rows": _rows(VacancyReportGenerator.build_deals(rows), tones),
        "sort": ("score", "desc"), "noun": "income properties"}


def price_drops(rows) -> dict:
    out = _rows(PriceDropReportGenerator.build_deals(rows), {
        **_score, **_cap, "drop_amt": lambda r: "good", "drop_pct": lambda r: "good",
        "status": lambda r: "good" if (r["status"] or "").lower() == "active" else ""})
    return {
        "subtitle": "Listings now asking less than their original price",
        "notes": ["Measured against the original list price on file: what the seller has already "
                  "conceded, and a sign of room left to negotiate."],
        "filters": [_filter("drop_pct", "Min drop %", "min"),
                    _filter("status", "Status", "is", options=_STATUS)],
        "columns": [*_PLACE, col("status", "Status"), col("original", "Original price", "money"),
                    col("asking", "Current price", "money"), col("drop_amt", "Drop $", "money"),
                    col("drop_pct", "Drop %", "pct1"), col("score", "Score", "score"),
                    col("cap_rate", "Cap rate", "pct2"), col("dom", "Days listed", "days")],
        "rows": out, "sort": ("drop_pct", "desc"), "noun": "reduced listings"}


_VERDICTS = {"under": "Underpriced", "market": "At market", "over": "Overpriced"}


def benchmarks(rows) -> dict:
    deals = BenchmarkReportGenerator.build_deals(rows)
    for d in deals:
        d["verdict_text"] = _VERDICTS.get(d["verdict"], "No comparables")
        d["comps"] = d["comps"] if d["basis"] else None
    out = _rows(deals, {
        "ppsf_delta": lambda r: {"under": "good", "over": "poor"}.get(r["verdict"], ""),
        "verdict_text": lambda r: {"under": "good", "over": "poor"}.get(r["verdict"], ""),
        "cap_delta": lambda r: _sign(r["cap_delta"])})
    under = sum(1 for d in out if d["verdict"] == "under")
    return {
        "subtitle": f"{under:,} of {len(out):,} properties are underpriced against similar listings",
        "notes": ["Each property against the average of similar listings, leaving itself out: the "
                  "same city and type where possible, then province and type, then type alone. "
                  f"Within {_MATERIAL_PCT:.0f}% counts as at market. A lower $/sq ft and a higher "
                  "cap rate are in the buyer's favour."],
        "filters": [_filter("verdict", "Verdict", "is", options=_VERDICTS),
                    _filter("comps", "Min comparables", "min")],
        "columns": [*_PLACE, col("ppsf", "$/sq ft", "money"),
                    col("peer_ppsf", "Similar $/sq ft", "money"),
                    col("ppsf_delta", "$/sq ft gap", "signed_pct1"),
                    col("cap", "Cap rate", "pct2"), col("peer_cap", "Similar cap", "pct2"),
                    col("cap_delta", "Cap gap", "pts"), col("comps", "Comparables", "int"),
                    col("basis", "Compared by", "capital"), col("verdict_text", "Verdict")],
        "rows": out, "sort": ("ppsf_delta", "asc"), "noun": "properties"}


# ── regulation thresholds ─────────────────────────────────────────────────────

def _effect(delta) -> str:
    return f"{delta:+.1f}" if delta else "±0.0"


def _effect_tone(delta) -> str:
    """Losing points to a rule is bad: removing it would raise the score."""
    return "poor" if delta > 0 else "good" if delta < 0 else ""


def regulation(props, scoring) -> dict:
    by_id = {r["id"]: r for r in RULES}
    rows = []
    for r in RegulationReportGenerator().build_rows(props, scoring):
        texts, tips = [], []
        for rule_id in r["rules"]:
            impact = r["impacts"].get(rule_id)
            texts.append(by_id[rule_id]["name"] + (
                f" ({impact['score_without']:.1f} without it, {_effect(impact['delta'])})"
                if impact else ""))
            tips.append(f"{by_id[rule_id]['jurisdiction']}: {r['details'][rule_id]}")
        rows.append({**r, "units": r["units"] or None, "floors": r["floors"] or None,
                     "asking": r["asking"] or None, "n_rules": len(r["rules"]),
                     "rules_text": " · ".join(texts), "rules_tip": " · ".join(tips)})
    return {
        "subtitle": "Rules that switch on with the number of doors",
        "notes": ["Screening aid, not legal advice. Thresholds were researched in November 2026, "
                  "and some depend on facts the app doesn't store (self-contained units, "
                  "construction dates, local by-laws)."],
        "filters": [
            _filter("status", "Status", "is", options={"active": "Active", "inactive": "Sold"},
                    value="active"),
            _filter("province", "Province", "is", options=_options(rows, "province")),
            _filter("rule", "Rule", "rule", options={
                "any": "Falls under at least one",
                **{r["id"]: f"{r['name']} ({r['jurisdiction']})" for r in RULES}}),
            _filter("min_doors", "Min doors", "min", "units"),
            _filter("max_doors", "Max doors", "max_or_none", "units")],
        "columns": [*_PLACE, col("province", "Prov"), col("score", "Score", "num1"),
                    col("units", "Doors", "int"), col("floors", "Floors", "int"),
                    col("asking", "Price", "money"), col("ppd", "Price / door", "money"),
                    col("n_rules", "Rules", "int"),
                    col("rules_text", "Rules that apply", wide=True, tip="rules_tip")],
        "rows": rows, "sort": ("units", "desc"), "noun": "properties",
        "context": CONTEXT_RULES}


def regulation_base(view, values) -> list:
    """Rows passing every filter except the rule one — what the rule counts are out of.
    A listing with no doors recorded counts as 0, so it passes a maximum."""
    top = values.get("max_doors")
    return [r for r in filter_rows(view, values) if top is None or (r["units"] or 0) <= top]


def regulation_rows(base, rule) -> list:
    if not rule:
        return base
    return [r for r in base if (r["rules"] if rule == "any" else rule in r["rules"])]


def regulation_rules(base) -> list:
    """Each rule with how many properties fall under it, and what removing it does to scores."""
    out = []
    for rule in RULES:
        pool = [r for r in base if rule["id"] in r["applicable"]]
        item = {**rule, "hits": sum(rule["id"] in r["rules"] for r in pool), "pool": len(pool),
                "effect": "No effect on the score", "effect_note": None, "effect_tone": ""}
        if rule.get("affects_score"):
            deltas = [r["impacts"][rule["id"]]["delta"] for r in base if rule["id"] in r["impacts"]]
            item["effect"] = "—"
            if deltas:
                avg = sum(deltas) / len(deltas)
                moved = sum(abs(d) >= 0.1 for d in deltas)
                item.update(
                    effect=f"Score {_effect(round(avg, 1))} on average without it",
                    effect_note=f"{moved} of {len(deltas)} move, from {_effect(min(deltas))} "
                                f"to {_effect(max(deltas))}",
                    effect_tone=_effect_tone(avg))
        out.append(item)
    return out


def regulation_bands(base) -> dict:
    """Properties per province by door count, as a table."""
    names = ["None"] + [b[0] for b in BANDS]
    provinces = sorted({r["province"] for r in base if r["province"]})

    def line(label, rows):
        counts = dict.fromkeys(names, 0)
        for r in rows:
            counts[r["band"] if r["units"] else "None"] += 1
        return {"province": label, **{f"b{i}": counts[n] for i, n in enumerate(names)},
                "total": len(rows)}

    rows = [line(p, [r for r in base if r["province"] == p]) for p in provinces]
    if len(provinces) > 1:
        rows.append(line("All", base))
    return {"columns": [col("province", "Province"),
                        *(col(f"b{i}", n if n == "None" else f"{n} doors", "int")
                          for i, n in enumerate(names)), col("total", "Total", "int")],
            "rows": rows}


# ── city opportunity ──────────────────────────────────────────────────────────

def _above(v, limit) -> bool:
    return v is not None and v > limit


def _below(v, limit) -> bool:
    return v is not None and v < limit


def _p1(v) -> str:
    return "—" if v is None else f"{v:.1f}%"


def _of100(v) -> str:
    return f"{int(v + 0.5)}/100" if v else "—"     # halves round up, as in the table


def _people(n) -> str:
    return f"{n:,.0f}" if n else "—"


def _city_tone(metric, v) -> str:
    # The city scoring ramps: green at or above the top of the ramp, red below the bottom.
    if v is None:
        return "info"
    if metric == "drop":
        return "good" if v > 2 else "fair" if v > 0 else "info"
    if metric == "dom":
        return "good" if v >= 90 else "fair" if v >= 60 else "info"
    return band(v, *{"cap": (10, 3), "coc": (15, -10), "irr": (18, 0), "dscr": (1.5, 1.0),
                     "score": (70, 45)}[metric])


def city(cities) -> dict:
    return {
        "subtitle": f"{len(cities):,} cities ranked · {sum(c['total'] for c in cities):,} properties",
        "notes": ["Opportunity needs both good deals and enough of them. Click a city for the "
                  "reasons behind its rank. With a price range set, only cities with an active "
                  "listing in it are ranked."],
        "filters": [_filter("price_min", "Min price", "price"),
                    _filter("price_max", "Max price", "price")],
        "columns": [col("rank", "Rank", "int"), col("city", "City", wide=True),
                    col("opportunity", "Opportunity", "score"), col("grade", "Grade"),
                    col("active", "Active", "int"), col("inactive", "Inactive", "int"),
                    col("deal_score", "Deal score", "score"), col("cap", "Cap rate", "pct1"),
                    col("coc", "CoCR", "pct1"), col("irr", "IRR", "pct1"),
                    col("avg_price", "Avg price", "money"), col("types", "Property types")],
        "cities": cities, "rows": city_rows(cities, {}), "sort": ("rank", "asc"),
        "noun": "cities"}


def city_rows(cities, values) -> list:
    """One row per city. A price range hides cities with no active listing in it, and the
    active count and average price then cover only the listings inside it."""
    low, high = values.get("price_min"), values.get("price_max")
    ranged = low is not None or high is not None
    out = []
    for i, c in enumerate(cities):
        prices = [p for p in c.get("active_prices") or []
                  if (low is None or p >= low) and (high is None or p <= high)]
        if ranged and not prices:
            continue
        shown = int(c["opportunity"] + 0.5)     # grade the number that is shown
        grade, tone = score_grade(shown)
        row = {
            "_city": i, "rank": len(out) + 1, "city": c["city"], "opportunity": shown,
            "grade": grade, "active": len(prices) if ranged else c["active"],
            "inactive": c["inactive"], "deal_score": c["active_deal_score"] or None,
            "cap": c["active_cap_rate"] or None, "coc": c["active_cash_on_cash"] or None,
            "irr": c["active_irr"] or None,
            "avg_price": (round(sum(prices) / len(prices)) if ranged
                          else c["active_avg_price"] or None),
            "types": ", ".join(f"{n} {t}" for t, n in sorted(
                (c.get("type_counts") or {}).items(), key=lambda x: -x[1])),
            "_ranged": ranged}
        row["_tone"] = {"opportunity": tone, "grade": tone,
                        "deal_score": _city_tone("score", row["deal_score"]),
                        **{k: _city_tone(k, row[k]) for k in ("cap", "coc", "irr")}}
        out.append(row)
    return out


def _city_verdict(c) -> dict:
    good, bad, context = [], [], []
    score, cap, coc = c["active_deal_score"], c["active_cap_rate"], c["active_cash_on_cash"]
    dom, drop, trend = c["active_days_on_market"], c["active_price_drop"], c["cap_trend"]
    if _above(score, 59.999):
        good.append(f"active deals average {score:.0f}/100")
    elif _above(score, 0) and score < 40:
        bad.append(f"weak active deals ({score:.0f}/100)")
    if _above(cap, 6.999):
        good.append(f"strong cap rate of {_p1(cap)}")
    elif _above(cap, 0) and cap < 5:
        bad.append(f"low cap rate ({_p1(cap)})")
    if _above(coc, 9.999):
        good.append(f"solid cash-on-cash return ({_p1(coc)})")
    elif _above(coc, 0) and coc < 5:
        bad.append(f"low cash-on-cash return ({_p1(coc)})")
    if _above(drop, 3):
        good.append(f"active listings reduced by {_p1(drop)} on average")
    if _above(dom, 89.999):
        good.append(f"active listings have been up {dom} days on average")
    elif _above(dom, 0) and dom < 30:
        bad.append(f"fast-moving market ({dom} days on average)")
    if c["active"] == 0:
        bad.append("no active listings")
    if (c["confidence"] or 0) < 0.5:
        bad.append(f"limited data ({c['total']} {'property' if c['total'] == 1 else 'properties'})")
    sold = c["inactive_deal_score"]
    if _above(sold, 59.999):
        context.append(f"inactive deals averaged {sold:.0f}/100")
    elif c["inactive"] > 0 and (sold or 0) < 40:
        context.append(f"inactive deals were weak ({sold or 0:.0f}/100)")
    if _above(trend, 0.5):
        context.append(f"cap rates are up {_p1(trend)} on inactive listings")
    elif _below(trend, -0.5):
        context.append(f"cap rates are down {_p1(-trend)} on inactive listings")
    if c["has_demo"]:
        growth, people = c["pop_growth"], c["population"]
        if _above(growth, 1.999):
            good.append(f"strong population growth ({growth:.2f}%/yr)")
        elif _above(growth, 0.499):
            context.append(f"steady population growth ({growth:.2f}%/yr)")
        elif _below(growth, 0):
            bad.append(f"declining population ({growth:.2f}%/yr)")
        if (people or 0) >= 50000:
            good.append(f"large market ({_people(people)} people)")
        elif (people or 0) < 5000:
            context.append(f"small market ({_people(people)} people)")
    else:
        context.append("no population data on file, so it isn't counted")
    return {"Strengths": good or ["no standout active figures"], "Headwinds": bad,
            "Context": context}


_FACTOR_SOURCES = {"active": "active listings", "inactive": "inactive listings",
                   "structure": "market structure", "cross": "active vs inactive",
                   "demo": "population"}


def city_detail(c, row) -> dict:
    """Everything behind one city's rank. ``row`` is its line in the (filtered) table."""
    trend, growth, people = c["cap_trend"], c["pop_growth"], c["population"]
    confidence = c["confidence"] or 0
    pending = c.get("pending_reanalysis") or 0
    active = [
        _line("Deal score", "n/a" if c.get("active_deal_score_na") else _of100(c["active_deal_score"]),
              _city_tone("score", c["active_deal_score"]),
              note=(f"{pending} of {c['active']} pending re-analysis" if pending
                    else "average of active listings")),
        _line("Cap rate", _p1(c["active_cap_rate"]), _city_tone("cap", c["active_cap_rate"]),
              note="strong from 10%"),
        _line("CoCR", _p1(c["active_cash_on_cash"]), _city_tone("coc", c["active_cash_on_cash"]),
              note="strong from 15%"),
        _line("IRR", _p1(c["active_irr"]), _city_tone("irr", c["active_irr"]),
              note="strong from 18%"),
        _line("DSCR", f"{c['active_dscr']:.2f}" if c["active_dscr"] else "—",
              _city_tone("dscr", c["active_dscr"]), note="strong from 1.5"),
        _line("Price drop", _p1(c["active_price_drop"]), _city_tone("drop", c["active_price_drop"]),
              note="from original list price"),
        _line("Days listed", "—" if c["active_days_on_market"] is None
              else str(c["active_days_on_market"]), _city_tone("dom", c["active_days_on_market"]),
              note="longer means a keener seller"),
        _line("Average price", money(row["avg_price"]),
              note=(f"{row['active']} in your price range" if row["_ranged"]
                    else "active listings")),
    ]
    context = [
        _line("Deal score, inactive", _of100(c["inactive_deal_score"]),
              _city_tone("score", c["inactive_deal_score"])),
        _line("Cap rate, inactive", _p1(c["inactive_cap_rate"]),
              _city_tone("cap", c["inactive_cap_rate"])),
        _line("CoCR, inactive", _p1(c["inactive_cash_on_cash"]),
              _city_tone("coc", c["inactive_cash_on_cash"])),
        _line("Cap rate trend", "—" if trend is None else f"{trend:+.1f}%",
              "good" if _above(trend, 0.1) else "poor" if _below(trend, -0.1) else "info",
              hint="active against inactive"),
        _line("Best deal score", _of100(c["best_score"]), _city_tone("score", c["best_score"])),
        _line("Data confidence", f"{confidence * 100:.0f}%" if confidence else "—",
              band(confidence, 0.8, 0.5), hint=f"from {c['total']} properties"),
        _line("Population", _people(people),
              "info" if not people else "good" if people >= 50000
              else "fair" if people >= 10000 else "info", hint="2021 census"),
        _line("Population growth", "—" if growth is None else f"{growth:+.2f}%/yr",
              "info" if growth is None else "good" if growth >= 2 else "fair" if growth >= 0.5
              else "info" if growth >= 0 else "poor", hint="2016 to 2021"),
    ]
    factors = sorted(c.get("factors") or [], key=lambda f: -f["points"])
    top = max([f["points"] for f in factors] + [1])
    return {
        "title": c["city"], "subtitle": f"Ranked {row['rank']} · {row['grade']}",
        "tiles": active, "verdict": _city_verdict(c), "context": context,
        "factors": [{"name": f["label"], "hint": f"{_FACTOR_SOURCES.get(f['source'], f['source'])}"
                                                 f" · weight {f['weight'] * 100:.1f}%",
                     "share": max(0, f["points"] / top), "value": f"{f['points']:.1f} pts"}
                    for f in factors],
        "totals": [{"name": name, "hint": hint, "share": v / 100, "value": f"{v:.0f}/100"}
                   for name, hint, v in (
                       ("Deal quality", "the factors added up", c.get("quality_score") or 0),
                       ("Market depth", f"{c['active']} active listings", c.get("depth_score") or 0),
                       ("Opportunity", "needs both quality and depth", row["opportunity"]))]}


# ── CMHC MLI cash-cap screen ──────────────────────────────────────────────────

_BINDS = {"ltv_price": "LTV × price", "ltv_lending_value": "LTV × lending value",
          "dcr": "DCR", "net_worth": "Net worth"}
MLI_VIEWS = {"ranked": "Fits cash cap", "ranked_unv": "Fits at MLI Standard (tier unverifiable)",
             "all": "All screened"}


def words(code) -> str:
    """'FITS_CASH_CAP' → 'Fits cash cap'."""
    return str(code or "").replace("_", " ").capitalize()


def mli(page, income_meta, cfg) -> dict:
    """``page`` is MLIScreenReportGenerator.page_data's result."""
    rows = []
    for i, r in enumerate(page["rows"]):
        aff, loan = r["affordability"] or {}, r["loan"] or {}
        share = aff.get("affordable_share")
        ltv = loan.get("effective_ltv")
        row = {
            "_i": i, "address": r["address"], "city": r["city"], "units": r["units"],
            "asking": r["asking"], "tier": (r["terms"] or {}).get("tier") or "—",
            "affordable": None if share is None else share * 100, "ad_cap": r["ad_cap_rate"],
            "cap": r["cap_rate"], "noi": r["noi"], "binds": _BINDS.get(loan.get("binding"), "—"),
            "ltv": None if ltv is None else ltv * 100, "loan": loan.get("total_loan"),
            "dcr": loan.get("dcr") or None, "cash": r["cash_required"],
            "max_price": r["max_price"], "flag": words(r["flag"])}
        row = {k: _clean(v) for k, v in row.items()}
        row["_tone"] = {
            "cash": "good" if r["asking_fits"] else "poor",
            "flag": {"FITS_CASH_CAP": "good", "UNVERIFIABLE": "fair"}.get(r["flag"], "poor")}
        rows.append(row)
    views = {
        "ranked": [rows[i] for i in page["ranked"]],
        "ranked_unv": [rows[i] for i in page["ranked_unv"]],
        "all": sorted(rows, key=lambda r: -(r["cap"] or -1e9))}
    for name, listed in views.items():
        views[name] = [{**r, "rank": n} for n, r in enumerate(listed, 1)]
    counts = page["counts"]
    notes = [
        "The loan is the lowest of four limits: LTV × price, LTV × lending value, debt coverage "
        "and net worth. The CMHC premium is added on top. Cash needed is price − loan + closing "
        "costs. Ranked by normalized cap rate, then by the highest affordable price. "
        f"{counts.get('NOT_ELIGIBLE', 0):,} listings under 5 units or not eligible are left out. "
        "Click a listing for its detail and every assumed input."]
    if income_meta:
        notes.append(f"Median renter income: {income_meta.get('file')}, data year "
                     f"{income_meta.get('data_year') or 'not stated'}, imported "
                     f"{income_meta.get('imported_at')}, {income_meta.get('centres')} centres.")
    return {
        "subtitle": f"Existing 5+ unit rentals · cash cap {money((cfg or {}).get('cash_cap', 0))}",
        "notes": notes,
        "warning": None if income_meta else (
            "No CMHC median renter income data is imported, so no affordability tier can be "
            "verified and listings run at MLI Standard terms (85% LTV, 40 years). Import the "
            "XLSX from CMHC's MLI Select page with scripts/import_median_renter_income.py."),
        "counts": " · ".join(f"{words(k)} {v:,}" for k, v in counts.items()),
        "columns": [col("rank", "#", "int"), col("address", "Address", wide=True),
                    col("city", "City"), col("units", "Units", "int"),
                    col("asking", "Asking", "money"), col("tier", "Tier"),
                    col("affordable", "Affordable", "pct0"), col("ad_cap", "Ad cap", "pct2"),
                    col("cap", "Normalized cap", "pct2"), col("noi", "Normalized NOI", "money"),
                    col("binds", "Limited by"), col("ltv", "Effective LTV", "pct1"),
                    col("loan", "Total loan", "money"), col("dcr", "DCR", "num2"),
                    col("cash", "Cash at asking", "money"), col("max_price", "Max price", "money"),
                    col("flag", "Result")],
        "views": views, "records": page["rows"], "sort": None, "noun": "listings in this view"}


def _assumed(a) -> dict:
    v = a["value"]
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = f"{v * 100:.2f}".rstrip("0").rstrip(".") + "%" if v < 1 else (
            f"{v:.2f}" if v < 100 else money(v))      # a ratio such as the minimum DCR
    return _line(a["name"][:1].upper() + a["name"][1:], str(v), note=a.get("note") or None)


def mli_detail(r) -> dict:
    """{title, subtitle, sections: [(title, icon, lines)], tags, reason} for one listing."""
    out = {"title": r["address"],
           "subtitle": " · ".join(str(x) for x in (r["city"], r["type"], words(r["flag"])) if x),
           "sections": [], "tags": [words(f) for f in r["flags"] or []], "reason": None}
    loan = r["loan"]
    if not loan:
        out["reason"] = r["reason"] or words(r["flag"])
        return out
    a, market, terms = r["affordability"] or {}, r["market"], r["terms"]
    aff = [_line("Market", f"{market['centre']} · {market['level']} · {market['data_year'] or '?'}"
                 if market else "no income data"),
           _line("Affordable rent up to", f"{money(a['threshold'])}/mo" if a.get("threshold") else "—")]
    for u in a.get("by_type") or []:
        aff.append(_line(f"{u['label']} × {u['count']}", f"{money(u['monthly'])}/mo",
                         "good" if u["affordable"] else "poor",
                         note="affordable" if u["affordable"] else "over"))
    if a.get("affordable_units") is not None:
        aff.append(_line("Affordable units", f"{a['affordable_units']} of {a['units']} "
                                             f"({a['affordable_share'] * 100:.0f}%)"))
    aff.append(_line("Tier", f"{terms['tier']} · {terms['max_ltv'] * 100:.0f}% / "
                             f"{terms['amort_years']} yr"))
    for key, label in (("vacant_affordable", "Vacant counted as affordable"),
                       ("vacant_not_affordable", "Vacant not affordable")):
        way = (a.get("both_ways") or {}).get(key)
        if way:
            points = way["points"]
            aff.append(_line(label, f"{way['affordable_units']} units · "
                             + ("Standard" if points is None else f"{points} pts")))
    if not a.get("verifiable"):
        aff.append(_line("Can't be verified", a.get("reason") or "—", "fair"))
    noi = [_line("Gross income", money(r["gross"])), _line("Vacancy", "−" + money(r["vacancy"])),
           _line("Effective gross income", money(r["egi"])),
           *(_line(k[:1].upper() + k[1:], "−" + money(v)) for k, v in (r["expense_lines"] or {}).items()),
           _line("Normalized NOI", money(r["noi"])),
           _line("Normalized cap rate", "—" if r["cap_rate"] is None else f"{r['cap_rate']:.2f}%"),
           _line("NOI in the ad", f"{money(r['ad_noi'])} · {r['ad_cap_rate']:.2f}%"
                 if r["ad_noi"] else "not stated")]
    debt = [_line(_BINDS[k], money(v), hint="the limit that applies" if k == loan["binding"] else None)
            for k, v in loan["limits"].items()]
    debt += [_line("Lending value", money(loan["lending_value"])),
             _line("Base loan", money(loan["base_loan"])),
             _line("Effective LTV", f"{loan['effective_ltv'] * 100:.1f}%"),
             _line("Premium", f"{loan['premium_rate'] * 100:.2f}% · {money(loan['premium'])}"),
             _line("Total loan", money(loan["total_loan"])),
             _line("Annual debt service", money(loan["annual_debt_service"])),
             _line("DCR", f"{loan['dcr']:.2f}" if loan["dcr"] else "—")]
    fits = r["asking_fits"]
    cash = [_line("Cash at asking", money(r["cash_required"]), "good" if fits else "poor"),
            _line("Cash cap", money(r["cash_cap"])),
            _line("Asking price", money(r["asking"]), "good" if fits else "poor",
                  note="affordable" if fits else "not affordable"),
            _line("Highest affordable price", money(r["max_price"]))]
    out["sections"] = [("Affordability", "groups", aff), ("Normalized NOI", "payments", noi),
                       ("Loan", "account_balance", debt),
                       ("Cash", "account_balance_wallet", cash),
                       ("Assumed inputs", "tune", [_assumed(x) for x in r["assumptions"] or []])]
    return out


# ── one property at a time ────────────────────────────────────────────────────

def best_first(deals) -> list:
    return sorted(deals, key=lambda d: (d.get("score") is None, -(d.get("score") or 0)))


def comparison_deals(rows) -> list:
    """Active, scored deals, best first, with the price per square foot worked out."""
    out = [{**r, "price_psf": r["asking"] / r["sqft"] if r.get("asking") and r.get("sqft") else None}
           for r in rows if r.get("score") is not None
           and (r.get("status") or "").strip().lower() == "active"]
    return best_first(out)


def deal_label(d) -> str:
    score = "—" if d.get("score") is None else f"{d['score']:.0f}/100"
    return f"{d['address']}, {d['city']} · {d['type']} · {score}"


def _pct_nm(v, places=1) -> str:
    return "n/m" if _clean(v) is None else f"{v:.{places}f}%"


# (lowest IRR for the step, colour, legend). Fixed colours: a heat map reads the same in
# light and dark mode, and its text colour is chosen for the cell, not the page.
HEAT = [(15, "#047857", "15% or more"), (10, "#34d399", "10–15%"), (6, "#a7f3d0", "6–10%"),
        (0, "#e2e8f0", "0–6%"), (-8, "#fecaca", "0 to −8%"), (-16, "#f87171", "−8 to −16%"),
        (None, "#b91c1c", "below −16%, or not meaningful")]


def heat_color(irr) -> str:
    irr = _clean(irr)
    if irr is not None:
        for low, color, _ in HEAT[:-1]:
            if irr >= low:
                return color
    return HEAT[-1][1]


def sensitivity_grid(deal) -> dict:
    """The heat map of one deal: column headings and rows of cells, the base case marked."""
    grid = deal["grid"]
    rents, caps, base_cap = grid["rent_factors"], grid["exit_caps"], grid["base_exit_cap"]
    base_row = min(range(len(rents)), key=lambda i: abs(rents[i] - 1))
    base_col = (None if base_cap is None
                else min(range(len(caps)), key=lambda i: abs(caps[i] - base_cap)))
    rows = []
    for i, cells in enumerate(grid["cells"]):
        change = round((rents[i] - 1) * 100)
        rows.append({"label": f"{change:+d}%" if change else "As estimated", "cells": [{
            "text": _pct_nm(c["irr"]), "color": heat_color(c["irr"]),
            "base": i == base_row and j == base_col,
            "tip": f"IRR {_pct_nm(c['irr'], 2)} · equity multiple "
                   f"{'n/m' if _clean(c['em']) is None else format(c['em'], '.2f') + 'x'} · "
                   f"entry cap {_pct_nm(c['entry_cap'], 2)}"} for j, c in enumerate(cells)]})
    return {
        "columns": [f"{c:.2f}%" for c in caps], "rows": rows,
        "tiles": [_line("Score", "—" if deal["score"] is None else f"{deal['score']:.0f}/100",
                        score_grade(deal["score"])[1]),
                  _line("Asking", money(deal["asking"])),
                  _line("IRR as estimated", _pct_nm(deal["base_irr"], 2)),
                  _line("Equity multiple", "—" if _clean(deal["base_em"]) is None
                        else f"{deal['base_em']:.2f}x"),
                  _line("Exit cap rate", "—" if base_cap is None else f"{base_cap:.2f}%")]}


def proforma_table(deal) -> dict:
    schedule = deal["schedule"]["rows"]
    last = len(schedule) - 1
    rows = []
    for y in schedule:
        debt = y["debt_service"]
        row = {"period": f"Year {y['year']}" if y["year"] else "Close", "noi": y["noi"],
               "debt": None if debt is None else -debt, "operating": y["operating_cf"],
               "sale": y["reversion"], "net": y["net_cf"], "total": y["cumulative"]}
        row["_tone"] = {k: _sign(row[k]) for k in ("operating", "net", "total")}
        rows.append(row)
    return {
        "tiles": [_line(f"IRR ({last}-yr)", _pct_nm(deal["irr"], 2)),
                  _line("Equity multiple", "—" if _clean(deal["em"]) is None else f"{deal['em']:.2f}x"),
                  _line("Equity invested", money(deal["equity"])),
                  _line("NOI growth", f"{deal['growth'] * 100:.2f}%/yr"),
                  _line("Exit price", money(deal["exit_price"])),
                  _line("Net sale proceeds", money(deal["net_sale"]))],
        "columns": [col("period", "Period"), col("noi", "NOI", "money"),
                    col("debt", "Debt service", "money"),
                    col("operating", "Operating cash flow", "money"),
                    col("sale", "Sale proceeds", "money"), col("net", "Net cash flow", "money"),
                    col("total", "Running total", "money")],
        "rows": rows}


# (label, field, format, better): better is 1 when higher wins, -1 when lower, 0 for neither.
_COMPARED = [
    ("Score", "score", lambda v: f"{v:.0f}/100", 1), ("Asking price", "asking", money, 0),
    ("Price / sq ft", "price_psf", money, -1), ("Cap rate", "cap_rate", lambda v: f"{v:.2f}%", 1),
    ("Cash-on-cash", "coc", lambda v: f"{v:.2f}%", 1), ("IRR", "irr", lambda v: f"{v:.2f}%", 1),
    ("Equity multiple", "em", lambda v: f"{v:.2f}x", 1), ("DSCR", "dscr", lambda v: f"{v:.2f}", 1),
    ("Annual cash flow", "cf_annual", money, 1),
    ("Days on market", "dom", lambda v: f"{v:,}", -1),
    ("Price drop", "price_drop", lambda v: f"{v:.1f}%" if v > 0 else "—", 1),
    ("Verified income", "verified_income_pct", lambda v: f"{v:.0f}%", 1)]


def comparison_table(deals) -> dict:
    """One column per deal, one row per measure; the best value is good, the weakest muted."""
    rows = []
    for label, field, fmt, better in _COMPARED:
        values = [_clean(d.get(field)) for d in deals]
        row = {"measure": label, "_tone": {},
               **{f"d{i}": "—" if v is None else fmt(v) for i, v in enumerate(values)}}
        present = [v for v in values if v is not None]
        if better and len(present) > 1 and min(present) != max(present):
            best, worst = (max(present), min(present))[::better]
            row["_tone"] = {f"d{values.index(best)}": "good", f"d{values.index(worst)}": "muted"}
        rows.append(row)
    return {"columns": [col("measure", "Measure"),
                        *(col(f"d{i}", f"{d['address']}, {d['city']}", "right", wide=True)
                          for i, d in enumerate(deals))],
            "rows": rows}


# ── pipeline summary ──────────────────────────────────────────────────────────

_BAND_COLORS = {"Excellent": "#047857", "Good": "#34d399", "Fair": "#fbbf24", "Weak": "#f87171"}


def pipeline(summary) -> dict:
    """``summary`` is PipelineReportGenerator.summarize's result."""
    def pct(v, places):
        return "—" if v is None else f"{v:.{places}f}%"

    median = summary["median_score"]

    def table(title, icon, first, items):
        return {"title": title, "icon": icon,
                "columns": [col("name", first, wide=True), col("count", "Deals", "int"),
                            col("value", "Value", "money"), col("value_pct", "Share", "pct1"),
                            col("avg_score", "Avg score", "num0")],
                "rows": items}

    return {
        "subtitle": "Quality and concentration across your active, scored deals",
        "tiles": [_line("Active deals", f"{summary['count']:,}"),
                  _line("Total asking", money(summary["total_value"])),
                  _line("Median score", "—" if median is None else f"{median:.0f}/100",
                        score_grade(median)[1]),
                  _line("Scoring good or better", pct(summary["pct_good_plus"], 0)),
                  _line("Median cap rate", pct(summary["median_cap"], 2)),
                  _line("Median IRR", pct(summary["median_irr"], 2)),
                  _line("Cash-flow positive", pct(summary["pct_cf_positive"], 0))],
        "bands": [{**b, "color": _BAND_COLORS[b["label"]]} for b in summary["score_bands"]],
        "tables": [table("By property type", "category", "Type", summary["by_type"]),
                   table("By province", "map", "Province", summary["by_province"]),
                   table("Top cities by value", "location_city", "City", summary["by_city"])]}
