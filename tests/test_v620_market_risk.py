"""v6.2.0 - Market Risk: population growth counts both ways; missing city data says so."""
import glob
import json
import sqlite3

import pytest

from data import seeds
from data.store import DataStore
from scoring.scorer import MARKET_NO_DATA, PropertyScorer, _growth_component, _liquidity_band

CFG = seeds.CONFIG_DEFAULTS["underwriting"]


def _band(growth, dist=80.0, pop=20_000):
    return _liquidity_band(dist, {"population": pop, "growth_pct_annual": growth}, CFG)


def test_faster_growth_never_makes_a_market_thinner():
    growths = [-3, -1, -0.5, 0, 0.9, 1, 1.9, 2, 2.9, 3, 6]
    thinness = [_band(g)[1] for g in growths]
    assert thinness == sorted(thinness, reverse=True)
    assert thinness[0] > thinness[2] > thinness[3] > thinness[5] > thinness[7] > thinness[9]


@pytest.mark.parametrize("growth,value", [
    (-1.01, 1.5), (-1.0, 1.0), (-0.01, 1.0), (0.0, 0.0), (0.99, 0.0),
    (1.0, -0.25), (2.0, -0.5), (3.0, -0.75), (9.0, -0.75)])
def test_step_edges(growth, value):
    assert _growth_component(growth, CFG["liquidity_growth_steps"]) == value


def test_growth_can_move_the_label_either_way():
    assert _band(0.5, dist=85)[0] == "moderate"
    assert _band(-0.5, dist=85)[0] == "thin"
    assert _band(0.5, dist=93, pop=2_755)[0] == "thin"
    assert _band(1.5, dist=93, pop=2_755)[0] == "moderate"


def test_thinness_stays_between_0_and_1():
    assert _band(5, dist=0, pop=2_000_000) == ("liquid", 0.0)
    assert _band(-5, dist=400, pop=100) == ("thin", 1.0)


@pytest.mark.parametrize("dist,demo", [
    (None, {"population": 5_000, "growth_pct_annual": 1}),
    (10, None), (10, {}),
    (10, {"population": None, "growth_pct_annual": 1}),
    (10, {"population": 5_000, "growth_pct_annual": None})])
def test_missing_city_data_is_not_graded(dist, demo):
    assert _liquidity_band(dist, demo, CFG) == (MARKET_NO_DATA, None)


def test_score_does_not_depend_on_the_market(tmp_path):
    store = DataStore(properties_path=str(tmp_path / "t.db"))
    rec = {"city": "Testville", "property_type": "Office", "asking_price": 500_000,
           "financing_robustness": 50.0, "results": [
               {"metric": "Cap Rate", "value": "8.5%"}, {"metric": "Days on Market", "value": "300"}]}
    scorer, seen = PropertyScorer(store), []
    for data in (None, {"population": 900_000, "growth_pct_annual": 4},
                 {"population": 500, "growth_pct_annual": -4}):
        if data:
            store.save_city_demographics("Testville", data)
            store.save_city_distance("Testville", {"distance_km": 150 if data["population"] < 1_000 else 0})
        out = scorer.score_property(rec)
        seen.append((out["market_risk"]["grade"], out["score"]))
    assert [g for g, _ in seen] == [MARKET_NO_DATA, "liquid", "thin"]
    assert len({s for _, s in seen}) == 1


def test_migration_v11_adds_the_steps_after_a_backup(tmp_path):
    path = str(tmp_path / "properties.db")
    old = json.loads(json.dumps(CFG))
    old.pop("liquidity_growth_steps")
    old["dom_stale_days"] = 222
    DataStore(properties_path=path).write_config("underwriting", old)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 10"); conn.commit(); conn.close()
    store = DataStore(properties_path=path)
    doc = store.read_config("underwriting")
    assert doc == {**old, "liquidity_growth_steps": CFG["liquidity_growth_steps"]}
    assert store.reanalysis_pending() is None
    assert len(glob.glob(str(tmp_path / "properties.backup-schema-v10-*.db"))) == 1
