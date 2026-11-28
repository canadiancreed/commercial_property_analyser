"""CMHC MLI cash-cap screen — EXISTING 5+ unit rentals.

For each listing: which MLI tier its rents earn (MLI Select affordability points, or
MLI Standard), a normalized NOI, the real maximum CMHC-insured loan (lowest of four
limits), the cash needed at the asking price, and the highest price that fits the
cash cap. Separate from the scoring pipeline — it changes no stored result or score.

Inputs come from the listing record as the rest of the tool reads it: the rents are
the tool's own resolved rents (the ad's figure where the listing gives one, else the
city market rate — the same input every other analysis uses). Every assumed value is
a named setting in the ``mli_screen`` config doc and is listed in each result's
``assumptions``. Optional per-listing fields the screen reads when present:
``ad_noi``, ``ad_expenses`` ({item: annual $}), ``other_income`` (annual $) and
``vacant_units`` (count).

Steps (see docs/mli-screen.md for the full rules):
  A  affordability  unit rent <= median renter income x 0.30 / 12; share of units
                    at/below it -> 100 / 70 / 50 pts, else MLI Standard. No income
                    data, or a unit type with no rent -> UNVERIFIABLE (run at Standard).
  B  normalized NOI gross - vacancy - (ad expenses + missing mgmt/reserve/R&M), or an
                    expense ratio when the ad states none (ESTIMATED_EXPENSES).
  C  max loan       min(LTV x price, LTV x lending value, DCR limit, net-worth limit);
                    premium on top; debt service on loan + premium.
  D  cash           price - base loan + closing costs; solve the max price <= cash cap.
"""
import math

from analysis.mortgage import amortization_payment
from analysis.deal_financing import loan_from_payment
from analysis import median_income

FLAG_FITS = "FITS_CASH_CAP"
FLAG_OVER = "OVER_CASH_CAP"
FLAG_UNVERIFIABLE = "UNVERIFIABLE"
FLAG_FAILS_DCR = "FAILS_DCR"
FLAG_NOT_ELIGIBLE = "NOT_ELIGIBLE"
FLAG_NO_RENT = "NO_RENT"
FLAG_NO_PRICE = "NO_PRICE"

_CONFIG_NAME = "mli_screen"
_REQUIRED = ("min_units", "affordable_rent_income_share", "affordability_tiers", "tier_terms",
             "affordability_commitment_years", "vacancy_rate", "management_pct_egi",
             "replacement_reserve_per_unit", "repairs_maintenance_per_unit",
             "expense_ratio_if_none_stated", "lending_cap_rate", "min_dcr",
             "underwriting_rate", "compounding", "borrower_net_worth",
             "net_worth_min_share_of_loan", "premium", "closing_cost_pct", "cash_cap")
_store = None
_cache = None


class MLIScreenConfigError(RuntimeError):
    pass


def set_store(store):
    global _store, _cache
    _store = store
    _cache = None


def load_config(force_reload: bool = False) -> dict:
    global _cache
    if _cache is not None and not force_reload:
        return _cache
    if _store is not None:
        data = _store.read_config(_CONFIG_NAME)
    else:
        import copy
        from data import seeds
        data = copy.deepcopy(seeds.CONFIG_DEFAULTS.get(_CONFIG_NAME) or {})
    missing = [k for k in _REQUIRED if k not in data]
    if missing:
        raise MLIScreenConfigError(
            f"MLI screen config is missing required key(s): {', '.join(missing)}")
    _cache = data
    return data


# ── A) affordability ───────────────────────────────────────────────────────

def points_for_share(share: float, cfg: dict):
    """Affordability points for a share of affordable units, or None (MLI Standard)."""
    for t in sorted(cfg["affordability_tiers"], key=lambda t: -t["min_share"]):
        if share >= t["min_share"] - 1e-12:
            return t["points"]
    return None


def affordability(unit_rents: list, income_match, cfg: dict, vacant_units: int = 0) -> dict:
    """Tier the listing on its per-unit rents. ``unit_rents`` is a list of
    {label, count, monthly}; ``income_match`` is median_income.match_market's result."""
    total = sum(u["count"] for u in unit_rents)
    out = {"units": total, "threshold": None, "affordable_units": None,
           "affordable_share": None, "points": None, "verifiable": False,
           "reason": "", "by_type": [], "vacant_units": vacant_units or 0,
           "both_ways": None}
    if not income_match:
        out["reason"] = "no median renter income data for this market"
        return out
    threshold = income_match["income"] * cfg["affordable_rent_income_share"] / 12
    out["threshold"] = threshold
    if total <= 0:
        out["reason"] = "no units"
        return out
    if any(u.get("monthly") is None for u in unit_rents):
        missing = ", ".join(u["label"] for u in unit_rents if u.get("monthly") is None)
        out["reason"] = f"no rent for {missing}"
        return out
    affordable = 0
    for u in unit_rents:
        ok = u["monthly"] <= threshold + 1e-9
        affordable += u["count"] if ok else 0
        out["by_type"].append({"label": u["label"], "count": u["count"],
                               "monthly": u["monthly"], "affordable": ok})
    v = max(0, min(int(vacant_units or 0), total))
    if v:
        # Which types are vacant is unknown: the rented units are assumed to share the
        # building's affordable mix. Financing uses the conservative count (vacant
        # units NOT affordable); both are reported.
        rented_aff = round(affordable * (total - v) / total)
        as_aff, as_not = rented_aff + v, rented_aff
        out["both_ways"] = {
            "vacant_affordable": {"affordable_units": as_aff, "share": as_aff / total,
                                  "points": points_for_share(as_aff / total, cfg)},
            "vacant_not_affordable": {"affordable_units": as_not, "share": as_not / total,
                                      "points": points_for_share(as_not / total, cfg)},
        }
        affordable = as_not
    out.update(affordable_units=affordable, affordable_share=affordable / total,
               points=points_for_share(affordable / total, cfg), verifiable=True)
    return out


def tier_terms(points, cfg: dict) -> dict:
    key = str(points) if points is not None else "standard"
    t = cfg["tier_terms"][key]
    return {"tier": f"MLI Select {points} pts" if points is not None else "MLI Standard",
            "points": points, "max_ltv": t["max_ltv"], "amort_years": t["amort_years"]}


# ── B) normalized NOI ──────────────────────────────────────────────────────

def _has_item(items: dict, *words) -> bool:
    return any(any(w in str(k).lower() for w in words) for k in items)


def normalized_noi(gross_rent: float, units: int, cfg: dict, *, other_income: float = 0.0,
                   ad_expenses: dict = None, property_taxes: float = 0.0) -> dict:
    gross = (gross_rent or 0.0) + (other_income or 0.0)
    vacancy = gross * cfg["vacancy_rate"]
    egi = gross - vacancy
    lines, added = {}, []
    estimated = not ad_expenses
    if estimated:
        # Property tax alone is not an operating statement; the ratio covers it.
        lines["expense ratio (assumed)"] = egi * cfg["expense_ratio_if_none_stated"]
    else:
        lines.update({str(k): float(v or 0) for k, v in ad_expenses.items()})
        if property_taxes and not _has_item(ad_expenses, "tax"):
            lines["property taxes (ad)"] = float(property_taxes)
        if not _has_item(ad_expenses, "manag"):
            lines["management (assumed)"] = egi * cfg["management_pct_egi"]
            added.append("management")
        if not _has_item(ad_expenses, "reserve"):
            lines["replacement reserve (assumed)"] = units * cfg["replacement_reserve_per_unit"]
            added.append("replacement reserve")
        if not _has_item(ad_expenses, "repair", "mainten"):
            lines["repairs & maintenance (assumed)"] = units * cfg["repairs_maintenance_per_unit"]
            added.append("repairs & maintenance")
    expenses = sum(lines.values())
    return {"gross": gross, "other_income": other_income or 0.0, "vacancy": vacancy,
            "egi": egi, "expenses": expenses, "expense_lines": lines,
            "noi": egi - expenses, "estimated_expenses": estimated, "added_items": added}


# ── C) loan limits ─────────────────────────────────────────────────────────

def premium_rate(ltv: float, amort_years: int, points, cfg: dict) -> float:
    """CMHC premium (% of loan) at a loan-to-value: base band + amortization
    surcharge, less the Select discount for the points tier."""
    p = cfg["premium"]
    base = p["schedule"][-1][1]
    for upper, rate in p["schedule"]:
        if ltv <= upper + 1e-9:
            base = rate
            break
    extra_years = max(0, amort_years - p["amortization_surcharge_base_years"])
    surcharge = math.ceil(extra_years / 5 - 1e-9) * p["amortization_surcharge_per_5yr"]
    disc = p["select_discount_by_points"].get(str(points), 0.0) if points is not None else 0.0
    return (base + surcharge) * (1 - disc)


def lending_cap_rate(city, province, cfg: dict):
    """(cap rate, source) — a per-market override or the default."""
    lc = cfg["lending_cap_rate"]
    key = f"{median_income.norm_name(city)}|{median_income.norm_province(province)}"
    if key in (lc.get("by_market") or {}):
        return lc["by_market"][key], f"market override ({key})"
    return lc["default"], "default"


def loan_limits(price: float, noi: float, terms: dict, cfg: dict, cap_rate: float) -> dict:
    """The four loan limits at ``price`` and the resulting insured loan."""
    ltv, amort, points = terms["max_ltv"], terms["amort_years"], terms["points"]
    rate, comp = cfg["underwriting_rate"], cfg["compounding"]
    lending_value = noi / cap_rate if noi > 0 else 0.0
    value_basis = min(price, lending_value) if lending_value > 0 else price
    max_ads = noi / cfg["min_dcr"] if noi > 0 else 0.0
    max_total_dcr = loan_from_payment(max_ads / 12, rate, amort, comp) if max_ads > 0 else 0.0
    fixed = {"ltv_price": ltv * price,
             "ltv_lending_value": ltv * lending_value,
             "net_worth": cfg["borrower_net_worth"] / cfg["net_worth_min_share_of_loan"]}
    # The premium band depends on the final LTV, and the DCR limit depends on the
    # premium (debt service is on loan + premium) — iterate to a fixed point.
    prem = premium_rate(ltv, amort, points, cfg)
    for _ in range(12):
        limits = dict(fixed, dcr=max_total_dcr / (1 + prem))
        base = max(0.0, min(limits.values()))
        eff_ltv = base / value_basis if value_basis > 0 else 0.0
        new_prem = premium_rate(eff_ltv, amort, points, cfg)
        if abs(new_prem - prem) < 1e-12:
            break
        prem = new_prem
    binding = min(limits, key=limits.get)
    total = base * (1 + prem)
    ads = amortization_payment(total, rate, amort * 12, comp) * 12 if total > 0 else 0.0
    return {"limits": limits, "binding": binding, "base_loan": base,
            "lending_value": lending_value, "effective_ltv": eff_ltv,
            "effective_ltv_on_price": base / price if price else 0.0,
            "premium_rate": prem, "premium": base * prem, "total_loan": total,
            "annual_debt_service": ads, "dcr": (noi / ads) if ads else None}


# ── D) cash and max price ──────────────────────────────────────────────────

def cash_required(price: float, base_loan: float, cfg: dict) -> float:
    return price - base_loan + price * cfg["closing_cost_pct"]


def max_affordable_price(noi: float, terms: dict, cfg: dict, cap_rate: float) -> float:
    """Highest price whose cash required stays within the cash cap (to $100)."""
    cap = cfg["cash_cap"]

    def cash(p):
        return cash_required(p, loan_limits(p, noi, terms, cfg, cap_rate)["base_loan"], cfg)

    lo, hi = 0.0, cap / cfg["closing_cost_pct"] if cfg["closing_cost_pct"] > 0 else cap * 100
    if cash(hi) <= cap:
        return hi
    while hi - lo > 100:
        mid = (lo + hi) / 2
        if cash(mid) <= cap:
            lo = mid
        else:
            hi = mid
    return math.floor(lo / 100) * 100


# ── per-listing screen ─────────────────────────────────────────────────────

def _unit_rents_for(record: dict, prop, resolver) -> tuple:
    """Per-type monthly rents + provenance notes. When the listing states only a
    building residential total, it is spread over the unit types in proportion to the
    city market rents (equal split when there are none) — an assumption, flagged."""
    rents = resolver.unit_rents(prop)
    notes = []
    res_total = prop.residential_rent if prop.residential_rent_user_entered else None
    if res_total:
        mkt = sum((u["monthly"] or 0) * u["count"] * 12 for u in rents)
        units = sum(u["count"] for u in rents)
        if mkt > 0 and all(u["monthly"] for u in rents):
            f = res_total / mkt
            for u in rents:
                u["monthly"] = u["monthly"] * f
                u["source"] = "ad total, split by market rents"
            notes.append("AD_TOTAL_ALLOCATED")
        elif units:
            for u in rents:
                u["monthly"] = res_total / 12 / units
                u["source"] = "ad total ÷ units"
            notes.append("AD_TOTAL_EQUAL_SPLIT")
    elif any(u["source"] != "specified" and u["monthly"] is not None for u in rents):
        notes.append("MARKET_RENTS")
    return rents, notes


def screen_property(record: dict, resolver, cfg: dict = None, income_data=None) -> dict:
    """Run the full screen on one stored listing record."""
    from analysis.report_builder import record_to_prop
    from analysis.financing_config import get_financing, mixed_use_commercial_gfa_share

    cfg = cfg or load_config()
    price = float(record.get("asking_price") or 0)
    base = {"address": record.get("address"), "city": record.get("city"),
            "province": record.get("province"), "type": record.get("property_type"),
            "status": record.get("status"), "mls": record.get("mls_number"),
            "asking": price, "flags": [], "assumptions": []}
    prop = record_to_prop(record)
    units = prop.unit_mix.total_units if prop.unit_mix else 0
    base["units"] = units

    # Eligibility: 5+ residential units (mixed-use also under CMHC's 30% rule). The
    # app's small-balance floor is a scoring convention and is NOT applied here.
    share = mixed_use_commercial_gfa_share(prop.property_type,
                                           prop.unit_mix.floors if prop.unit_mix else 1)
    fin = get_financing(prop.property_type, units, loan_estimate=None,
                        commercial_gfa_share=share)
    if units < cfg["min_units"] or not fin.get("cmhc_eligible"):
        why = (f"{units} units < {cfg['min_units']}" if units < cfg["min_units"]
               else fin.get("mli_eligibility") or "not CMHC-eligible")
        return dict(base, flag=FLAG_NOT_ELIGIBLE, reason=why)
    if price < cfg.get("min_valid_asking_price", 1):
        return dict(base, flag=FLAG_NO_PRICE,
                    reason=f"no usable asking price (${price:,.0f})")

    try:
        gross_rent, _ = resolver.resolve(prop)
    except ValueError as e:
        return dict(base, flag=FLAG_NO_RENT, reason=str(e))
    if not gross_rent:
        return dict(base, flag=FLAG_NO_RENT, reason="no rent resolved")

    assumptions = base["assumptions"]

    def assume(name, value, note=""):
        assumptions.append({"name": name, "value": value, "note": note})

    # A) affordability
    income = median_income.match_market(prop.city, prop.province, data=income_data)
    rents, rent_notes = _unit_rents_for(record, prop, resolver)
    base["flags"] += rent_notes
    vacant = int(record.get("vacant_units") or 0)
    aff = affordability(rents, income, cfg, vacant_units=vacant)
    terms = tier_terms(aff["points"] if aff["verifiable"] else None, cfg)
    if income:
        assume("median renter income", round(income["income"]),
               f"{income['centre']} · {income['level']} · data year {income['data_year'] or '?'}")
        if income["level"] != "exact":
            base["flags"].append(f"INCOME_{income['level'].upper()}")
    else:
        base["flags"].append("NO_INCOME_DATA")
    if vacant:
        base["flags"].append("VACANT_UNITS")
        assume("vacant units counted as", "not affordable",
               "conservative case used for financing; both cases reported")
    if "AD_TOTAL_ALLOCATED" in rent_notes:
        assume("per-unit rents", "ad total split by market rents",
               "the ad gives a building total only")
    elif "AD_TOTAL_EQUAL_SPLIT" in rent_notes:
        assume("per-unit rents", "ad total ÷ units", "no market rents for this city")

    # B) normalized NOI
    nn = normalized_noi(gross_rent, units, cfg,
                        other_income=float(record.get("other_income") or 0),
                        ad_expenses=record.get("ad_expenses") or None,
                        property_taxes=float(record.get("property_taxes") or 0))
    assume("vacancy", cfg["vacancy_rate"], "of gross income")
    if nn["estimated_expenses"]:
        base["flags"].append("ESTIMATED_EXPENSES")
        assume("expense ratio", cfg["expense_ratio_if_none_stated"],
               "of EGI — the ad states no expenses")
    for item in nn["added_items"]:
        key = {"management": "management_pct_egi",
               "replacement reserve": "replacement_reserve_per_unit",
               "repairs & maintenance": "repairs_maintenance_per_unit"}[item]
        assume(item, cfg[key], "not listed in the ad")
    noi = nn["noi"]
    ad_noi = record.get("ad_noi")

    # C) loan
    cap_rate, cap_src = lending_cap_rate(prop.city, prop.province, cfg)
    assume("lending cap rate", cap_rate, cap_src)
    assume("underwriting rate", cfg["underwriting_rate"], f"{terms['amort_years']}-yr amortization")
    assume("min DCR", cfg["min_dcr"])
    assume("borrower net worth", cfg["borrower_net_worth"],
           f"loan <= net worth / {cfg['net_worth_min_share_of_loan']:.2f}")
    assume("closing costs", cfg["closing_cost_pct"], "of price")
    assume("cash cap", cfg["cash_cap"])
    assume("premium schedule", cfg["premium"].get("effective"), "CMHC standard rental housing")
    loan = loan_limits(price, noi, terms, cfg, cap_rate)

    # D) cash
    cash = cash_required(price, loan["base_loan"], cfg)
    max_price = max_affordable_price(noi, terms, cfg, cap_rate) if noi > 0 else 0.0

    if noi <= 0:
        cash_flag = FLAG_FAILS_DCR
    elif cash <= cfg["cash_cap"]:
        cash_flag = FLAG_FITS
    elif loan["binding"] == "dcr":
        cash_flag = FLAG_FAILS_DCR
    else:
        cash_flag = FLAG_OVER
    flag = FLAG_UNVERIFIABLE if (not aff["verifiable"] and cash_flag != FLAG_FAILS_DCR) else cash_flag
    if terms["points"] is not None:
        base["flags"].append(f"AFFORDABILITY_COMMITMENT_{cfg['affordability_commitment_years']}YR")

    return dict(
        base, flag=flag, cash_flag=cash_flag, reason=aff["reason"],
        market=income, affordability=aff, terms=terms,
        gross=nn["gross"], other_income=nn["other_income"], vacancy=nn["vacancy"],
        egi=nn["egi"], expenses=nn["expenses"], expense_lines=nn["expense_lines"],
        noi=noi, cap_rate=noi / price * 100,
        ad_noi=ad_noi, ad_cap_rate=(ad_noi / price * 100) if ad_noi else None,
        loan=loan, cash_required=cash, max_price=max_price,
        asking_fits=cash <= cfg["cash_cap"], cash_cap=cfg["cash_cap"],
    )


def screen_all(records: list, resolver, cfg: dict = None, income_data=None) -> dict:
    """Screen every record. Returns {"results", "ranked", "ranked_unverifiable",
    "counts"}: ``ranked`` = FITS_CASH_CAP by normalized cap rate, then max price;
    ``ranked_unverifiable`` = tier UNVERIFIABLE but fits the cash cap at MLI Standard."""
    cfg = cfg or load_config()
    results = []
    for r in records:
        try:
            results.append(screen_property(r, resolver, cfg, income_data))
        except Exception as e:   # one bad record never sinks the batch
            results.append({"address": r.get("address"), "city": r.get("city"),
                            "flag": "ERROR", "reason": f"{type(e).__name__}: {e}",
                            "flags": [], "assumptions": []})

    def key(x):
        return (-(x.get("cap_rate") or 0), -(x.get("max_price") or 0))

    ranked = sorted((x for x in results if x["flag"] == FLAG_FITS), key=key)
    ranked_unv = sorted((x for x in results if x["flag"] == FLAG_UNVERIFIABLE
                         and x.get("cash_flag") == FLAG_FITS), key=key)
    counts = {}
    for x in results:
        counts[x["flag"]] = counts.get(x["flag"], 0) + 1
    return {"results": results, "ranked": ranked, "ranked_unverifiable": ranked_unv,
            "counts": counts}
