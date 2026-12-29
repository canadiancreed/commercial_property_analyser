"""Two-level mortgage-cover (DSCR) warning for a stored listing.

  "uncovered" (red)   DSCR under `dscr_warning_uncovered` (1.00): the income does not
                      cover the mortgage at the asking price.
  "thin"      (amber) DSCR under `dscr_warning_thin` (1.20): covered, with little cushion.

Display only: it never changes the score, and it does not depend on the DSCR weight. It is
NOT a statement that a listing is unviable - only that the asking price does not support the
assumed loan - so each warning also carries the price at which cover reaches the 1.20 line.

There is no warning when DSCR can't be calculated (no debt, or no income analysis). Both
lines live in the `screener` settings document.
"""
import math

from analysis.screener_config import load_screener_config


def record_dscr(record: dict):
    """The listing's DSCR, or None when it could not be calculated. Prefers the unrounded
    value stored by the analysis: the displayed row is rounded to two decimals, so 1.197
    reads "1.20". Falls back to that row for a record analysed before the value was stored."""
    raw = record.get("dscr")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw):
        return float(raw)
    row = next((r for r in (record.get("results") or []) if r.get("metric") == "DSCR"), None)
    try:
        value = float(str(row["value"])) if row else None
    except (TypeError, ValueError, KeyError):
        return None                                   # "N/A (no debt)"
    return value if value is not None and math.isfinite(value) else None


def assess(record: dict):
    """None, or {"level", "label", "text", "dscr", "price", "target"} for the listing."""
    dscr = record_dscr(record)
    if dscr is None:
        return None
    cfg = load_screener_config()
    uncovered, thin = cfg["dscr_warning_uncovered"], cfg["dscr_warning_thin"]
    dscr = round(dscr, 6)                             # absorb float noise at the line itself
    if dscr >= thin:
        return None
    if dscr < uncovered:
        level, line, meaning = "uncovered", uncovered, "doesn't cover the mortgage at asking price"
    else:
        level, line, meaning = "thin", thin, "thin mortgage cover at asking price"
    return {
        "level":  level,
        "label":  f"DSCR below {line:.2f}",
        "text":   f"DSCR below {line:.2f} — {meaning}",
        "dscr":   dscr,
        "price":  _price_for(record, dscr, thin),
        "target": thin,
    }


def _price_for(record: dict, dscr: float, target: float):
    """Asking price (rounded down to $1,000) at which DSCR reaches ``target`` with the same
    income, rate, amortization and down-payment share. The loan is sized on price plus
    construction, so debt service scales with that total. None when no positive price does."""
    price = record.get("asking_price") or 0
    build = record.get("construction_cost") or 0
    if price <= 0 or dscr <= 0:
        return None
    needed = math.floor(((price + build) * dscr / target - build) / 1000) * 1000
    return needed if needed > 0 else None
