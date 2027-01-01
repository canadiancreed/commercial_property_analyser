"""
What one property's detailed report says, as plain data — no HTML and no UI toolkit.

The desktop app draws this with its own cards (poc_nicegui/app.py, ``open_report``), so the
report follows the app's look and its light / dark theme. The portfolio-wide Investment
report (reporting/property_report.py) is still a standalone HTML page.

Every line is a dict: ``name``, ``value``, ``tone`` (good / fair / poor / info) and optional
``hint`` (beside the name), ``note`` (under the value), ``note_tone`` and ``link``.
"""
from urllib.parse import quote

from analysis.metrics.returns import METRIC_MARKET_STALENESS

# (title, icon, metric names). A name ending in * matches the first metric starting with it.
METRIC_SECTIONS = [
    ("Income", "payments", ["Gross Potential Rent", "Vacancy Rate", "Effective Gross Income",
                            "Expense Ratio", "NOI", "Cap Rate", "Op Expense Ratio"]),
    ("Cash flow", "account_balance_wallet", ["Annual Cash Flow", "Monthly Cash Flow", "CoCR"]),
    ("Returns", "trending_up", ["IRR (*", "Equity Multiple", "NOI Growth Assumption"]),
    ("Mortgage & financing", "account_balance", [
        "Loan Amount", "Down Payment", "Construction Cost", "Total Project Cost",
        "Monthly Payment", "Annual Debt Svc", "Max LTV", "LTV Max Loan", "DSCR Max Loan",
        "Max Supportable Loan", "Binding Constraint", "Refi Headroom"]),
    ("Debt", "credit_score", ["DSCR", "Break-Even NOI", "Break-Even NOI %",
                              "Break-Even Occupancy %", "Stress Test (+2%)"]),
    ("Financing robustness", "shield", [
        "Rate Risk (scheduled)", "Amortization Risk (conditional)", "Rate Margin Spread",
        "Break-Even Financing", "Financing Verdict", "Financing Robustness"]),
    ("Pricing", "sell", ["Price/Sq Ft (*", "GRM", "Tax Load", "Price Drop %", "Loan to Value"]),
    ("Exit", "logout", ["Exit Cap Rate", "Exit Cap Ratio", "Exit Price"]),
    ("Units & CMHC", "apartment", [
        "Units", "Price / Door", "Avg Rent / Door", "MLI Eligible", "MLI Max Loan (Standard)",
        "MLI Max Loan (Select)", "MLI Amortization", "MLI Note", "MLI Small-Balance Flag"]),
    ("Components", "storefront", ["Commercial Share of GPR", "Commercial Majority",
                                  "Commercial Lease Expiry"]),
    ("Market", "insights", ["CELOC Speed Score", METRIC_MARKET_STALENESS, "Seller Bleed"]),
    ("Hotel operations", "hotel", [
        "Hotel Rooms", "ADR", "Occupancy Rate", "RevPAR", "NRevPAR (low dist.)",
        "NRevPAR (mid dist.)", "NRevPAR (high dist.)", "Rev/Room/Yr", "GOP Margin",
        "GOP Amount", "CPOR", "FF&E Reserve"]),
    ("Industrial", "factory", [
        "Clear Height", "Dock Doors", "Drive-In Doors", "Warehouse Income", "Office Income",
        "Yard Income", "Door Income", "Total Industrial Rev", "Blended Rate"]),
]

CONFIDENCE = {"HIGH": ("High confidence", "good"), "MED": ("Medium confidence", "fair"),
              "LOW": ("Approximate — details required", "poor")}

_LEVERS = {
    "price":        ("Asking price", "negotiate down to"),
    "rent":         ("Annual rent", "needs to reach"),
    "rate":         ("Interest rate", "refinance at or below"),
    "down_pct":     ("Down payment", "increase to"),
    "construction": ("Construction cost", "finished, or not needed"),
}


def money(n) -> str:
    if n is None:
        return "—"
    return f"-${-n:,.0f}" if n < 0 else f"${n:,.0f}"


def _num(n, suffix="", places=2) -> str:
    return "—" if n is None else f"{n:,.{places}f}{suffix}"


def _pct(fraction, places=0) -> str:
    return "—" if fraction is None else f"{fraction * 100:.{places}f}%"


def _line(name, value, tone="info", **extra) -> dict:
    return {"name": name, "value": value, "tone": tone, **extra}


def score_grade(score) -> tuple:
    """(label, tone) for an investment score."""
    if score is None:
        return "No analysis", "info"
    if score >= 75:
        return "Excellent", "good"
    if score >= 55:
        return "Good", "good"
    if score >= 35:
        return "Fair", "fair"
    return "Weak", "poor"


def grade_tone(label) -> str:
    """Tone of a stored metric grade. Failures are checked first, so "FAIL: fails all
    realistic terms" and "NO CELOC" don't match a milder word."""
    text = (label or "").lower()
    for tone, words in (
            ("poor", ("poor", "bleed", "fail", "risk", "no celoc", "fragile")),
            ("fair", ("fair", "friction", "moderate", "caution")),
            ("good", ("good", "excellent", "pass", "celoc", "robust"))):
        if any(w in text for w in words):
            return tone
    return "info"


def ramp_tone(metric, value, ramps) -> str:
    """Green at or above the ceiling this listing was scored on, red below the floor."""
    ramp = (ramps or {}).get(metric)
    if value is None or not ramp:
        return "info"
    return "good" if value >= ramp[1] else "fair" if value >= ramp[0] else "poor"


def map_urls(row) -> tuple:
    """(embedded street view, Google Maps search) for the full address."""
    where = quote(", ".join(x for x in (row["address"], row["city"], row["province"]) if x), safe="")
    return (f"https://www.google.com/maps?q={where}&layer=c&output=svembed",
            f"https://www.google.com/maps/search/?api=1&query={where}")


def headline(row) -> list:
    """The stat tiles across the top."""
    score, ramps = row["score"], row["ramps"]
    label, tone = score_grade(score)
    asking = row["asking"]
    drop = row["price_drop"] or 0
    tiles = [
        _line("Score", "—" if score is None else f"{score:.0f}/100", tone, note=label),
        _line("Asking", money(asking),
              note=f"{drop:.2f}% below list" if drop > 0 else None),
    ]
    if score is not None:
        cf = row["cf_annual"]
        cf_pct = cf / asking * 100 if asking and cf is not None else None
        tiles += [
            _line("Cap rate", _num(row["cap_rate"], "%"), ramp_tone("cap_rate", row["cap_rate"], ramps)),
            _line("CoCR", _num(row["coc"], "%"), ramp_tone("coc", row["coc"], ramps)),
            _line("IRR", _num(row["irr"], "%"), ramp_tone("irr", row["irr"], ramps)),
            _line("Annual cash flow", money(cf), ramp_tone("cf_pct", cf_pct, ramps)),
        ]
    return tiles


def property_lines(row) -> list:
    sqft, asking = row["sqft"] or 0, row["asking"]
    lines = [_line("MLS #", row["mls"] or "—"), _line("Type", row["type"]),
             _line("Total sq ft", f"{sqft:,.0f}")]
    if sqft > 0 and asking:
        lines.append(_line("Price / total sq ft", money(asking / sqft)))
    lines += [_line("Asking price", money(asking)), _line("Original price", money(row["original"]))]
    if row["construction"] > 0:
        lines.append(_line("Construction", "+" + money(row["construction"])))
    lines += [
        _line("Property taxes", money(row["taxes"]) + "/yr"),
        _line("Down payment", _pct(row["down_pct"])),
        _line("Interest rate", _pct(row["rate"], 2)),
        _line("Term / hold", f"{row['term'] or '—'} yr / {row['hold'] or '—'} yr"),
        _line("Expense ratio", _pct(row["expense_ratio"])),
        _line("Lease type", row["lease_type"] or "—"),
        _line("Listed", row["listed"] or "—"),
    ]
    if row["dist_km"] is not None:
        lines.append(_line("Distance", f"{row['dist_km']} km to {row['dist_centre'] or 'centre'}"))
    return lines


def metric_sections(row) -> list:
    """[(title, icon, lines)] from the stored analysis, leaving out empty sections."""
    results = {}
    for r in row["results"] or []:
        results[r["metric"]] = r
    out = []
    for title, icon, names in METRIC_SECTIONS:
        lines = []
        for name in names:
            key = (next((m for m in results if m.startswith(name[:-1])), None)
                   if name.endswith("*") else name)
            if key not in results:
                continue
            # "value — annotation": the annotation goes underneath, in small text.
            value, _, note = str(results[key]["value"]).partition(" — ")
            lines.append(_line(key, value, grade_tone(results[key].get("grade")), note=note or None))
        if lines:
            out.append((title, icon, lines))
    return out


def score_bars(row) -> list:
    """[{name, weight, value}] highest first. A None value means this stored analysis
    predates the factor: it is pending a re-analysis, never a zero."""
    weights = row["weights"] or {}
    bars = [{"name": k, "weight": round(weights[k] * 100), "value": v}
            for k, v in (row["breakdown"] or {}).items() if weights.get(k, 0) > 0]
    return sorted(bars, key=lambda b: -1 if b["value"] is None else b["value"], reverse=True)


def mli_select_line(row):
    """The MLI Select score beside the normal one, or None when it doesn't apply."""
    if not row["mli_eligible"] or row["select_score"] is None:
        return None
    gap = row["select_gap"]
    return _line("Score on MLI Select terms", f"{row['select_score']:.0f}"
                 + (f" ({gap:+.1f})" if gap is not None else ""))


def market_lines(row) -> list:
    if not row["dom_band"]:
        return []
    lines = [
        _line("Days on market", f"{row['dom']} days ({row['dom_band']})"),
        _line("Price change", f"{_num(row['price_drop'], '%')} from original ({row['price_drop_band']})"),
        _line("Market", row["liquidity_band"] or "—"),
    ]
    verified = row["verified_income_pct"]
    if verified is not None:
        lines.append(_line("Income", f"{verified:.0f}% verified / {100 - verified:.0f}% estimated"))
    if row["deal_context_read"]:
        lines.append(_line("Read", row["deal_context_read"]))
    return lines


def regulation_lines(row) -> list:
    lines = []
    for g in row["regulations"] or []:
        line = _line(g["name"], g["detail"], hint=g["jurisdiction"], note=g["confidence"],
                     link=g["source"])
        if g.get("score_without") is not None:
            d = g.get("delta") or 0
            line["effect"] = f"Score {_num(row['score'], places=1)} → {g['score_without']:.1f} without this rule ({d:+.1f})"
            line["effect_tone"] = "poor" if d > 0 else "good" if d < 0 else "info"
        lines.append(line)
    return lines


def history_lines(row) -> list:
    lines = []
    for ev in row["history"] or []:
        when = ev.get("date") or "—"
        if ev["kind"] == "listed":
            lines.append(_line("Listed", money(ev["price"]), hint=when))
        elif ev["kind"] == "price":
            # A reduction is good for a buyer.
            label, arrow, tone = {"down": ("Price reduced", "▼ ", "good"),
                                  "up": ("Price increased", "▲ ", "poor")}.get(
                ev.get("dir"), ("Price changed", "", "info"))
            lines.append(_line(label, arrow + money(ev["price"]), tone, hint=when))
        elif ev["kind"] == "status":
            lines.append(_line("Went inactive (off-market)" if ev["status"] == "inactive"
                               else "Reactivated (relisted)", ev["status"], hint=when))
    return lines


def rent_lines(row) -> list:
    return [t for t in row["rent_breakdown"] or [] if t and not t.startswith("  ⚠")]


def _lever_value(lever, v) -> str:
    # Money in full: a shortened target could miss the score it promises.
    if lever == "rate":
        return f"{v * 100:.2f}%"
    if lever == "down_pct":
        return f"{v * 100:.1f}%"
    return money(v) + ("/yr" if lever == "rent" else "")


def _step_hint(step) -> str:
    """In a combination a step can go the other way (a rent below today's estimate, a
    smaller down payment), so its hint says which."""
    lever, value, today = step["lever"], step["value"], step.get("today")
    if lever == "rent" and today is not None:
        if abs(value - today) <= 1:
            return "confirm today's estimate and enter it"
        if value < today:
            return "no higher than"
    if lever == "price" and today is not None and value > today:
        return "a real price, around"
    if lever == "down_pct":
        return "decrease to"
    return _LEVERS[lever][1]


def target_cards(row) -> list:
    """[{title, intro, lines, text}] — how this listing gets to 75 and to 100."""
    if row["score"] is not None and row["score"] >= 99.5:
        return [{"title": "Already scores 100/100", "intro": "This is an exceptional investment.",
                 "lines": [], "text": None}]
    cards = []
    for title, targets in (("What would make this green (75+)?", row["green_targets"]),
                           ("What would make this a 100/100?", row["targets"])):
        if targets:
            cards.append({
                "title": title, "text": None,
                "intro": ("Each change shown on its own — any one of them is enough."
                          if len(targets) > 1 else "This change is enough on its own."),
                "lines": [_line(_LEVERS[k][0], _lever_value(k, v), "good", hint=_LEVERS[k][1])
                          for k, v in targets.items()]})
    best = row["best_possible"]
    if best:
        route = best.get("route") or []
        if route:
            cards.append({
                "title": "What would make this a 100/100?", "text": None,
                "intro": ("It takes all of these together." if len(route) > 1
                          else "It takes this change."),
                "lines": [_line(_LEVERS[s["lever"]][0], _lever_value(s["lever"], s["value"]),
                                "good", hint=_step_hint(s)) for s in route]})
        cards.append({
            "title": ("Why isn't this 100 already?" if len(route) == 1
                      else "Why isn't one change enough for 100?"),
            "intro": None, "lines": [], "text": " ".join(best["reasons"])})
    return cards
