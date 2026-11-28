"""Score impact of the door-count rules that change financing.

Only two regulation rules feed the score, both through financing: the 1-4 / 5+
unit split (``fin_commercial``) and CMHC MLI (``cmhc_mli``). For a property that
falls under one, we re-analyse it twice — as-is and with the rule switched off
(``financing_config.rules_disabled``) — and report the difference.

The difference is measured fresh-vs-fresh (both runs share today's rates and
config), then applied to the score the app currently shows, so
``score_without = current score + delta`` always adds up even when a stored
analysis has drifted slightly from a fresh one. Nothing is saved.
"""
from analysis import financing_config
from analysis.report_builder import record_to_prop, score_key
from reporting.regulation_report import classify

# Regulation-report rule id → the financing switch that removes it.
SCORE_RULES = {
    "fin_commercial": financing_config.RULE_FIVE_PLUS,
    "cmhc_mli":       financing_config.RULE_CMHC_MLI,
}


def _fresh_score(p, resolver, scorer, analyzer_cls):
    record = analyzer_cls(record_to_prop(p), resolver).to_record(existing=p)
    return scorer.score_property(record).get("score")


def rule_impacts(p, rule_ids, resolver, scorer, analyzer_cls, current_score) -> dict:
    """{rule_id: {"score_without": x, "delta": d}} for each score-affecting rule in
    ``rule_ids``. ``delta`` = score without the rule − score with it (positive means
    the rule is costing the deal points). Empty when nothing applies or the property
    can't be analysed (e.g. no market rent for its city)."""
    wanted = [r for r in rule_ids if r in SCORE_RULES]
    if not wanted or current_score is None:
        return {}
    try:
        base = _fresh_score(p, resolver, scorer, analyzer_cls)
    except Exception:
        return {}
    if base is None:
        return {}
    out = {}
    for rule_id in wanted:
        try:
            with financing_config.rules_disabled(SCORE_RULES[rule_id]):
                alt = _fresh_score(p, resolver, scorer, analyzer_cls)
        except Exception:
            continue
        if alt is None:
            continue
        delta = round(alt - base, 1)
        out[rule_id] = {
            "score_without": round(min(100.0, max(0.0, current_score + delta)), 1),
            "delta": delta,
        }
    return out


def property_impacts(p, resolver, scorer, analyzer_cls, current_score) -> dict:
    """rule_impacts for whichever score-affecting rules this property falls under."""
    ids = [rule_id for rule_id, _ in classify(p)]
    return rule_impacts(p, ids, resolver, scorer, analyzer_cls, current_score)


def portfolio_scoring(props, resolver, scorer, analyzer_cls) -> dict:
    """{score_key(p): {"score": current score, "impacts": {...}}} for every
    property — the input the Regulation Thresholds report takes."""
    out = {}
    for p in props:
        score = scorer.score_property(p).get("score")
        out[score_key(p)] = {
            "score": score,
            "impacts": property_impacts(p, resolver, scorer, analyzer_cls, score),
        }
    return out
