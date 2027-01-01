"""Pipeline summary: the figures behind the desktop app's report.

Every other report is per-deal or per-city; this one steps back and reads the
whole pipeline of deals under consideration at once — how much capital it would
take, how the quality is distributed, and where the exposure is concentrated by
asset type and geography. It answers "across everything I'm looking at, is the
book any good, and am I over-weighted anywhere?" for a buyer screening many
listings rather than underwriting one.

Only active, scored deals count — the pipeline is what you could still act on.
Quality bands reuse the app's named grades (Excellent >=75, Good >=55,
Fair >=35, Weak below).
"""

# Named score bands, matching the opportunity grades used elsewhere in the app.
_BANDS = [("Excellent", 75), ("Good", 55), ("Fair", 35), ("Weak", 0)]


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    mid = n // 2
    return xs[mid] if n % 2 else (xs[mid - 1] + xs[mid]) / 2.0


def _band(score):
    for label, lo in _BANDS:
        if score >= lo:
            return label
    return "Weak"


class PipelineReportGenerator:
    """Pipeline-level quality + concentration figures."""

    @staticmethod
    def summarize(rows: list) -> dict:
        """Aggregate the active, scored deals into pipeline-level figures. Pure
        function of the rows so it is unit-testable without the UI."""
        deals = [r for r in rows
                 if r.get("score") is not None
                 and (r.get("status") or "").strip().lower() == "active"]
        n = len(deals)
        total_value = sum(r.get("asking") or 0 for r in deals)
        scores = [r.get("score") for r in deals]

        band_counts = {label: 0 for label, _ in _BANDS}
        for r in deals:
            band_counts[_band(r.get("score") or 0)] += 1
        score_bands = [{"label": label, "count": band_counts[label],
                        "pct": (band_counts[label] / n * 100.0) if n else 0.0}
                       for label, _ in _BANDS]

        def _group(key):
            g = {}
            for r in deals:
                name = (r.get(key) or "—").strip() or "—"
                e = g.setdefault(name, {"name": name, "count": 0, "value": 0.0,
                                        "_scores": []})
                e["count"] += 1
                e["value"] += r.get("asking") or 0
                if r.get("score") is not None:
                    e["_scores"].append(r["score"])
            out = []
            for e in g.values():
                out.append({
                    "name": e["name"], "count": e["count"], "value": e["value"],
                    "value_pct": (e["value"] / total_value * 100.0) if total_value else 0.0,
                    "avg_score": (sum(e["_scores"]) / len(e["_scores"]))
                                 if e["_scores"] else None,
                })
            out.sort(key=lambda x: (-x["value"], -x["count"]))
            return out

        good_plus = sum(1 for r in deals if (r.get("score") or 0) >= 55)
        cf_pos = sum(1 for r in deals if (r.get("cf_annual") or 0) > 0)

        return {
            "count": n,
            "total_value": total_value,
            "median_score": _median(scores),
            "pct_good_plus": (good_plus / n * 100.0) if n else 0.0,
            "median_cap": _median([r.get("cap_rate") for r in deals]),
            "median_irr": _median([r.get("irr") for r in deals]),
            "pct_cf_positive": (cf_pos / n * 100.0) if n else 0.0,
            "score_bands": score_bands,
            "by_type": _group("type"),
            "by_province": _group("province"),
            "by_city": _group("city")[:12],
        }
