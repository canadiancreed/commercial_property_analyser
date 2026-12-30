"""What would it take? For one listing, the single change (price, rent, interest rate or
down payment) that lifts it to a green score or to 100. When no single change reaches 100, the
combination of changes that does, and why one is not enough.

Every trial is a full re-analysis scored exactly as the app would score it, and a target is
returned only after its ROUNDED value has been scored and reaches the goal. The score does not
always keep rising along a lever (a cap rate above the risk threshold costs points), so each
lever is scanned outward from today's value and the first point that reaches the goal is
narrowed down, rather than assuming the far end is the best one.
"""
import math

from analysis.underwriting_config import cap_rate_risk_threshold, load_underwriting_config

PERFECT_SCORE = 99.5      # displays as 100
GREEN_SCORE   = 75.0      # the "Excellent" band of the property report

_REFINE_STEPS = 9


def _round_out(value, step, up):
    """Round away from today's value, so rounding never undershoots the goal."""
    n = value / step
    n = math.ceil(n - 1e-9) if up else math.floor(n + 1e-9)
    return round(n * step, 6)


class _Lever:
    """A lever's path from today's value (t=0) to its limit (t=1)."""

    def __init__(self, key, base, limit, step, points, geometric=False):
        self.key, self.base, self.limit, self.step, self.points = key, base, limit, step, points
        self.up, self.geometric = limit > base, geometric

    def at(self, t):
        if self.geometric:
            return self.base * (self.limit / self.base) ** t
        return self.base + (self.limit - self.base) * t

    def rounded(self, t):
        return _round_out(self.at(t), self.step, self.up)

    def usable(self, value):
        """A real change from today's value (at least 0.1%), and still a positive number."""
        if value <= 0:
            return False
        return value > self.base * 1.001 if self.up else value < self.base * 0.999


class TargetSolver:
    def __init__(self, scorer, record, record_to_prop_fn, analyzer_class, resolver):
        self._scorer, self._p = scorer, record
        # Trials start from the listing's inputs. Its stored results and history are replaced
        # or ignored by a re-analysis, so they are left out rather than copied every time.
        self._inputs = {k: v for k, v in record.items()
                        if k not in ("results", "select_results", "price_history", "status_history")}
        self._limit    = cap_rate_risk_threshold(record.get("property_type"))
        self._rate_low = None
        self._to_prop, self._analyzer, self._resolver = record_to_prop_fn, analyzer_class, resolver

    # ── one trial ─────────────────────────────────────────────────────────

    def _with_rent(self, rec, total):
        """The record as it would be with this total rent typed in, split between commercial
        and residential as it is today."""
        rec["annual_rent"] = total
        if self._p.get("annual_rent_user_entered") and self._p.get("annual_rent"):
            return
        comm, res = self._p.get("commercial_rent") or 0, self._p.get("residential_rent") or 0
        for key, amount in (("commercial_rent", comm), ("residential_rent", res)):
            if amount:
                rec[key] = total * amount / (comm + res)
                rec[f"{key}_user_entered"] = True

    def _trial(self, changes=None):
        """(score, record, scored) with the changes made; score 0 if it can't be analysed."""
        changes, rec = changes or {}, dict(self._inputs)
        if "construction" in changes:
            rec["construction_cost"] = changes["construction"]
        if "price" in changes:
            rec["asking_price"] = changes["price"]
        if "rent" in changes:
            self._with_rent(rec, changes["rent"])
        try:
            prop = self._to_prop(rec)
            # The rate and down payment come from Settings, not the record.
            if "rate" in changes:
                rec["interest_rate"] = prop.interest_rate = changes["rate"]
            if "down_pct" in changes:
                rec["down_payment_pct"] = prop.down_payment_pct = changes["down_pct"]
            analysis = self._analyzer(prop, self._resolver)
            rec.update(analysis.to_record(existing=rec))
            financing = getattr(analysis, "_financing", None)
            if isinstance(financing, dict):
                self._rate_low = financing.get("rate_low")
            scored = self._scorer.score_property(rec, _compute_select=False)
            return scored.get("score") or 0.0, rec, scored
        except Exception:
            return 0.0, None, None

    def _rent_today(self):
        p = self._p
        if p.get("annual_rent_user_entered") and p.get("annual_rent"):
            return p["annual_rent"]
        return (p.get("commercial_rent") or 0) + (p.get("residential_rent") or 0)

    # ── search ────────────────────────────────────────────────────────────

    def _levers(self):
        p, out = self._p, []
        price = p.get("asking_price") or 0
        if price > 0:
            out.append(_Lever("price", price, price * 0.10, 1000, 14, geometric=True))
        rent = self._rent_today()
        if rent > 0:
            out.append(_Lever("rent", rent, rent * 5, 100, 12, geometric=True))
        rate = p.get("interest_rate", 0.045) or 0
        # Never below the lowest rate lenders offer this type (Settings): a target nobody
        # can get is no target.
        lowest = self._rate_low or 0.005
        if rate > lowest:
            out.append(_Lever("rate", rate, lowest, 0.0001, 4))
        down = p.get("down_payment_pct", 0.20) or 0
        if 0 < down < 0.95:
            out.append(_Lever("down_pct", down, 0.95, 0.001, 6))
        return out

    def _narrow(self, lever, lo, hi, goal):
        """The smallest change that reaches ``goal``, between t=lo (misses) and t=hi (hits),
        or None if its rounded value does not really reach it."""
        while lever.rounded(lo) != lever.rounded(hi) and hi - lo > 1e-6:
            mid = (lo + hi) / 2
            if self._trial({lever.key: lever.at(mid)})[0] >= goal:
                hi = mid
            else:
                lo = mid
        value = lever.rounded(hi)
        if lever.usable(value) and self._trial({lever.key: value})[0] >= goal:
            return value
        return None

    def _peak(self, lever, points):
        """Look closely around the best scanned point: the range that reaches 100 can be
        narrower than the scan's steps. Adds what it tries to ``points``."""
        i = max(range(len(points)), key=lambda k: points[k][1])
        lo = points[max(i - 1, 0)][0]
        hi = points[min(i + 1, len(points) - 1)][0]
        for _ in range(_REFINE_STEPS // 2):
            a, b = lo + (hi - lo) / 3, hi - (hi - lo) / 3
            sa, sb = (self._trial({lever.key: lever.at(t)})[0] for t in (a, b))
            points += [(a, sa), (b, sb)]
            if max(sa, sb) >= PERFECT_SCORE:
                break
            lo, hi = (lo, b) if sa >= sb else (a, hi)
        points.sort()

    def solve(self) -> dict:
        """{"perfect": {lever: value}, "green": {lever: value}, "best": {...} | None}.
        ``best`` is filled only when nothing reaches 100: the highest score any one change
        gets to, that change, why it stops there, and the ``route``: the changes that reach
        100 together."""
        out  = {"perfect": {}, "green": {}, "best": None}
        today = self._scorer.score_property(self._p)
        base  = today.get("score")
        self._cap_today = today.get("cap_rate") or 0
        self._trial()                           # also learns the type's lowest rate
        if base is None or base >= PERFECT_SCORE:
            return out
        goals = [("perfect", PERFECT_SCORE)]
        if base < GREEN_SCORE:
            goals.append(("green", GREEN_SCORE))
        peaks = []
        for lever in self._levers():
            points = [(0.0, base)]
            for i in range(1, lever.points + 1):
                t = i / lever.points
                points.append((t, self._trial({lever.key: lever.at(t)})[0]))
                if points[-1][1] >= PERFECT_SCORE:
                    break
            if lever.geometric and 0 < max(s for _, s in points) < PERFECT_SCORE:
                self._peak(lever, points)
            for name, goal in goals:
                hit = next((i for i, (_, s) in enumerate(points) if i and s >= goal), None)
                if hit is not None:
                    value = self._narrow(lever, points[hit - 1][0], points[hit][0], goal)
                    if value is not None:
                        out[name][lever.key] = value
            peaks.append((max(points[1:], key=lambda x: x[1]), lever))
        if not out["perfect"] and peaks:
            out["best"] = self._best(peaks, base)
            if out["best"]:
                out["best"]["route"] = self._route()
        return out

    # ── why 100 is out of reach ───────────────────────────────────────────

    def _best(self, peaks, base):
        (t, _), lever = max(peaks, key=lambda x: x[0][1])
        value = lever.rounded(t)
        score, rec, scored = self._trial({lever.key: value}) if lever.usable(value) else (0, None, None)
        if rec is None or score <= base:
            return {"score": base, "lever": None, "value": None,
                    "reasons": self._reasons()}
        return {"score": score, "lever": lever.key, "value": value,
                "reasons": self._reasons()}

    def _cap_cut(self, cap):
        """The share of the score lost to a cap rate above the risk threshold."""
        cfg = load_underwriting_config()
        return min(cfg["cap_rate_risk_max_haircut"], cfg["cap_rate_risk_slope"]
                   * max(0.0, cap - self._limit))

    def _rent_is_estimated(self, rec, scored):
        """True when estimated rents alone cost this listing points."""
        multiplier = rec.get("confidence_multiplier") or 1.0
        return multiplier / (1 - self._cap_cut(scored.get("cap_rate") or 0)) < 0.995

    def _reasons(self):
        """What takes points off this listing whatever single thing changes."""
        _, rec, scored = self._trial()
        reasons, build = [], self._p.get("construction_cost") or 0
        if build > 0:
            share = build / (build + (self._p.get("asking_price") or 0)) * 100
            reasons.append(f"Construction is {share:.0f}% of the total cost, and points come off "
                           f"for it whatever the price or rent is.")
        if self._cap_today > 100:
            reasons.append("The asking price is too low to be real, so the cap rate means nothing.")
        elif 0 < self._cap_today < 1:
            reasons.append(f"The rent on file gives a cap rate of only {self._cap_today:.2f}%, so "
                           f"check that it is the full yearly rent.")
        elif self._cap_today > self._limit:
            reasons.append(f"The cap rate is already {self._cap_today:.1f}%. Above {self._limit:g}% "
                           f"points come off for this property type, because it can mean a hidden "
                           f"risk or an overestimated rent.")
        if rec and self._rent_is_estimated(rec, scored):
            reasons.append("Part of the rent is a city average, and a few points come off until "
                           "the actual rent is entered.")
        return reasons or ["No one change brings every factor to full marks."]

    # ── the combination that does reach 100 ───────────────────────────────

    def _route(self):
        """[{lever, value, today}] that reach 100 together, or None if none was found.

        The loan terms stay the ones assumed for the type. Construction takes points off
        whatever else changes, so it is settled first. Then the price (or the rent) is set so
        the cap rate earns full marks without passing the type's limit. Today's estimated rent
        has to be confirmed as well only if that alone does not get there."""
        fixed, today = {}, self._rent_today()
        if (self._p.get("construction_cost") or 0) > 0:
            fixed["construction"] = 0
        found = None
        for start in (fixed, {**fixed, "rent": round(today)}):
            _, rec, scored = self._trial(start)
            if rec is not None and scored["cap_rate"] > 0:
                found = self._priced_right(start, scored)
            if found or today <= 0:
                break
        if not found:
            return None
        now = {"price": self._p.get("asking_price"), "rent": today,
               "construction": self._p.get("construction_cost")}
        return [{"lever": k, "value": found[k], "today": now[k]}
                for k in ("construction", "price", "rent") if k in found]

    def _priced_right(self, changes, scored):
        """``changes`` plus the price or rent that lands the cap rate between full marks and
        the type's limit, if that reaches 100; else None. Tries the cap rates nearest today's
        first, so the change is the smallest one."""
        cap_now, top = scored["cap_rate"], self._limit
        full = min((scored.get("ramps") or {}).get("cap_rate", [0, top])[1], top)
        steps = max(1, math.ceil((top - full) / 0.1))
        caps = sorted((full + (top - full) * i / steps for i in range(steps + 1)),
                      key=lambda c: abs(c - cap_now))
        options = [{}] if full <= cap_now <= top else []
        price, rent = self._p.get("asking_price") or 0, changes.get("rent") or self._rent_today()
        if cap_now < full * 0.1:
            # The rent on file is next to nothing, so the rent is what has to change. The cap
            # rate is stored to two decimals, too coarse to scale from here: measure it again.
            rent *= full / cap_now
            _, _, scored = self._trial({**changes, "rent": rent})
            if not scored or not scored["cap_rate"]:
                return None
            options = [{"rent": _round_out(rent * cap / scored["cap_rate"], 100, up=True)}
                       for cap in caps]
            caps = []
        for cap in caps:
            if cap >= cap_now:
                options.append({"price": _round_out(price * cap_now / cap, 1000, up=False)})
                continue
            # The cap rate is too high, not too low: the rent would have to be lower, or the
            # price is a placeholder and needs to be a real one.
            lower = _round_out(rent * cap / cap_now, 100, up=False)
            options.append({"rent": lower} if lower > rent * 0.1
                           else {"price": _round_out(price * cap_now / cap, 1000, up=True)})
        for option in options:
            trial = {**changes, **option}
            if all(v > 0 for v in option.values()) and self._trial(trial)[0] >= PERFECT_SCORE:
                return trial
        return None
