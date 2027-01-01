"""
v6.1.0 - whole-portfolio reports: DataStore.read_snapshot and the early-stopping target
search. Both are speed-ups only, so these pin that results do not change.
"""
import threading
from unittest.mock import MagicMock

import pytest

from data.store import DataStore
from scoring.scorer import PropertyScorer


@pytest.fixture
def store(tmp_path):
    s = DataStore(properties_path=str(tmp_path / "t.db"))
    s.save_commercial_rates("Ottawa", "ON", {"Office": 20.0})
    return s


def _count_connects(store, monkeypatch):
    calls, real = [], store._connect
    monkeypatch.setattr(store, "_connect", lambda: calls.append(1) or real())
    return calls


class TestReadSnapshot:
    def test_reads_each_table_once_inside(self, store, monkeypatch):
        calls = _count_connects(store, monkeypatch)
        with store.read_snapshot():
            for _ in range(5):
                store.read_config("score_weights")
                store.load_commercial_rates()
        assert len(calls) == 2

    def test_reads_fresh_outside_and_after(self, store):
        with store.read_snapshot():
            assert store.load_commercial_rates()["ottawa"]["office"] == 20.0
        store.save_commercial_rates("Ottawa", "ON", {"Office": 30.0})
        assert store.load_commercial_rates()["ottawa"]["office"] == 30.0

    def test_other_threads_are_not_affected(self, store):
        seen = []
        with store.read_snapshot():
            store.load_commercial_rates()
            store.save_commercial_rates("Ottawa", "ON", {"Office": 30.0})
            t = threading.Thread(target=lambda: seen.append(
                store.load_commercial_rates()["ottawa"]["office"]))
            t.start(); t.join()
            assert store.load_commercial_rates()["ottawa"]["office"] == 20.0
        assert seen == [30.0]

    def test_nesting_and_errors_leave_it_off(self, store, monkeypatch):
        with pytest.raises(RuntimeError):
            with store.read_snapshot():
                with store.read_snapshot():
                    pass
                store.load_commercial_rates()
                raise RuntimeError
        calls = _count_connects(store, monkeypatch)
        store.load_commercial_rates(); store.load_commercial_rates()
        assert len(calls) == 2


class TestTargetSearch:
    """A stand-in score that reaches 100 exactly at a known value of one lever."""

    def _solve(self, lever, reached):
        rec = {"asking_price": 1_000_000, "commercial_rent": 50_000,
               "interest_rate": 0.06, "down_payment_pct": 0.25}
        calls = []

        class Scorer(PropertyScorer):
            def score_property(self, p, *a, **k):
                calls.append(1)
                changed = p.get(lever) is not None and p.get(lever) != rec.get(lever)
                return {"score": 100.0 if changed and reached(p[lever]) else 50.0,
                        "breakdown": {}, "cap_rate": 5.0}

        analyzer = MagicMock()
        analyzer.return_value.to_record.return_value = {}
        return Scorer(MagicMock()).solve_goals(
                rec, lambda r: MagicMock(), analyzer, None)["perfect"], len(calls)

    @pytest.mark.parametrize("lever,reached,expected", [
        ("asking_price",     lambda v: v <= 612_345,  {"price": 612_000}),
        ("annual_rent",      lambda v: v >= 81_234,   {"rent": 81_300}),
        ("interest_rate",    lambda v: v <= 0.04567,  {"rate": 0.0456}),
        ("down_payment_pct", lambda v: v >= 0.4321,   {"down_pct": 0.433}),
        ("asking_price",     lambda v: v <= 999_900,  {}),          # too close to today's
    ])
    def test_finds_the_rounded_target_without_60_steps(self, lever, reached, expected):
        targets, calls = self._solve(lever, reached)
        assert targets == expected
        assert calls < 100
