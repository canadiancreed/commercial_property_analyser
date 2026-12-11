"""
Scraper robustness (v5.11.1): the Firefox launcher fails fast when the scraper is
already running, and every price lookup records why it landed on its outcome.

No browser is started and no website is contacted: the launcher is driven with a
fake Playwright BrowserType, and the diagnostics are pure functions.
"""
import logging
import os

import pytest

from scraping import firefox_launcher as fl
from scraping import realtor_scraper as rs


class _FakeFirefox:
    """Stands in for playwright.firefox; fails the first ``fail_times`` launches."""

    def __init__(self, fail_times=0):
        self.calls = 0
        self._fail_times = fail_times

    def launch_persistent_context(self, user_data_dir, **kwargs):
        self.calls += 1
        if self.calls <= self._fail_times:
            raise RuntimeError("BrowserType.launch_persistent_context: Failed to launch\n"
                               "  long multi-line browser log\n  more log")
        return ("context", user_data_dir, kwargs)


@pytest.fixture
def no_holders(monkeypatch):
    monkeypatch.setattr(fl, "profile_holder_pids", lambda path: [])


# ── Launcher: already running ─────────────────────────────────────────────────

class TestAlreadyRunning:
    def test_refuses_when_a_firefox_holds_the_profile(self, tmp_path, monkeypatch):
        monkeypatch.setattr(fl, "profile_holder_pids", lambda path: [4321, 99])
        ff = _FakeFirefox()
        with pytest.raises(fl.FirefoxProfileInUseError) as err:
            fl.launch_persistent_firefox(ff, str(tmp_path / "profile"))
        assert "pid=4321" in str(err.value) and "pid=99" in str(err.value)
        assert ff.calls == 0                      # never attempts a launch

    def test_the_live_profile_is_not_touched(self, tmp_path, monkeypatch):
        profile = tmp_path / "profile"; profile.mkdir()
        (profile / "parent.lock").write_text("held")
        (profile / "cookies.sqlite").write_text("session")
        monkeypatch.setattr(fl, "profile_holder_pids", lambda path: [1])
        with pytest.raises(fl.FirefoxProfileInUseError):
            fl.launch_persistent_firefox(_FakeFirefox(), str(profile))
        assert sorted(os.listdir(profile)) == ["cookies.sqlite", "parent.lock"]
        assert os.listdir(tmp_path) == ["profile"]          # nothing renamed aside

    def test_internal_relaunch_skips_the_guard(self, tmp_path, monkeypatch):
        monkeypatch.setattr(fl, "profile_holder_pids", lambda path: [1])
        ff = _FakeFirefox()
        ctx = fl.launch_persistent_firefox(ff, str(tmp_path / "p"), detect_running=False)
        assert ctx[0] == "context" and ff.calls == 1

    def test_is_a_runtime_error_so_existing_handlers_still_catch_it(self):
        assert issubclass(fl.FirefoxProfileInUseError, RuntimeError)


# ── Launcher: a profile that will not open ────────────────────────────────────

class TestEscalation:
    def test_launches_first_time_and_passes_options_through(self, tmp_path, no_holders):
        ff = _FakeFirefox()
        ctx = fl.launch_persistent_firefox(ff, str(tmp_path / "p"), headless=True, locale="en-CA")
        assert ff.calls == 1 and ctx[2] == {"headless": True, "locale": "en-CA"}

    def test_clears_stale_locks_then_retries(self, tmp_path, no_holders):
        profile = tmp_path / "p"; profile.mkdir()
        for name in ("parent.lock", ".parentlock", "lock"):
            (profile / name).write_text("stale")
        (profile / "cookies.sqlite").write_text("session")
        ff = _FakeFirefox(fail_times=1)
        fl.launch_persistent_firefox(ff, str(profile))
        assert ff.calls == 2
        assert os.listdir(profile) == ["cookies.sqlite"]    # locks gone, session kept

    def test_reset_is_a_last_resort_and_renames_rather_than_deletes(self, tmp_path, no_holders):
        profile = tmp_path / "p"; profile.mkdir()
        (profile / "cookies.sqlite").write_text("session")
        ff = _FakeFirefox(fail_times=2)
        fl.launch_persistent_firefox(ff, str(profile))
        assert ff.calls == 3
        aside = [d for d in os.listdir(tmp_path) if d != "p"]
        assert len(aside) == 1 and ".broken-" in aside[0]
        assert os.listdir(tmp_path / aside[0]) == ["cookies.sqlite"]

    def test_reset_can_be_forbidden(self, tmp_path, no_holders):
        profile = tmp_path / "p"; profile.mkdir()
        (profile / "cookies.sqlite").write_text("session")
        ff = _FakeFirefox(fail_times=5)
        with pytest.raises(RuntimeError) as err:
            fl.launch_persistent_firefox(ff, str(profile), allow_profile_reset=False)
        assert "allow_profile_reset=False" in str(err.value)
        assert ff.calls == 2 and os.listdir(tmp_path) == ["p"]
        assert os.listdir(profile) == ["cookies.sqlite"]

    def test_gives_up_with_the_profile_path_after_a_reset(self, tmp_path, no_holders):
        ff = _FakeFirefox(fail_times=5)
        with pytest.raises(RuntimeError) as err:
            fl.launch_persistent_firefox(ff, str(tmp_path / "p"))
        assert str(tmp_path / "p") in str(err.value) and ff.calls == 3

    def test_error_text_is_trimmed_to_one_line(self):
        assert "\n" not in fl._short(RuntimeError("first line\nsecond line\nthird"))


# ── Lookup diagnostics ────────────────────────────────────────────────────────

class TestWhyNotFound:
    def test_no_realtor_links_is_a_recall_miss(self):
        reason = rs._diagnose_no_candidates(["https://example.com/x"], "12 King St", "Ottawa")
        assert "no realtor.ca links" in reason

    def test_empty_search_result(self):
        assert "no realtor.ca links" in rs._diagnose_no_candidates([], "12 King St", "Ottawa")
        assert "no realtor.ca links" in rs._diagnose_no_candidates(None, "12 King St", "Ottawa")

    def test_only_non_listing_pages(self):
        reason = rs._diagnose_no_candidates(
            ["https://www.realtor.ca/on/ottawa/real-estate-for-sale"], "12 King St", "Ottawa")
        assert "none were listing pages" in reason and "1 realtor.ca link" in reason

    def test_rejected_listings_name_the_slugs(self):
        links = ["https://www.realtor.ca/real-estate/111/99-queen-st-clarence-rockland",
                 "https://www.realtor.ca/real-estate/222/5-main-st-ottawa",
                 "https://www.realtor.ca/real-estate/111/99-queen-st-clarence-rockland"]
        reason = rs._diagnose_no_candidates(links, "12 King St, Rockland", "Rockland")
        assert "3 listing link(s) found but none matched" in reason
        assert "street='12 King St'" in reason and "city='Rockland'" in reason
        assert reason.count("99 queen st clarence rockland") == 1      # de-duplicated
        assert "5 main st ottawa" in reason

    def test_long_slug_lists_are_capped(self):
        links = [f"https://www.realtor.ca/real-estate/{i}/{i}-elm-st-ottawa" for i in range(1, 10)]
        reason = rs._diagnose_no_candidates(links, "1 Oak St", "Ottawa")
        assert reason.endswith("…") and "6 elm st ottawa" in reason and "7 elm st ottawa" not in reason

    def test_lookup_label(self):
        assert rs._addr_label(" 12 King St ", "Ottawa", "ON") == "12 King St | Ottawa | ON"
        assert rs._addr_label("12 King St", "", None) == "12 King St"

    def test_fetch_result_carries_a_reason(self):
        assert rs.FetchResult(outcome=rs.OUTCOME_NOT_FOUND).reason == ""
        assert rs.FetchResult(outcome=rs.OUTCOME_BLOCKED, reason="robot check").reason == "robot check"


class TestDiagnosticsLog:
    @pytest.fixture(autouse=True)
    def _restore_logger(self):
        before, level, propagate = list(rs.logger.handlers), rs.logger.level, rs.logger.propagate
        yield
        for h in list(rs.logger.handlers):
            if h not in before:
                rs.logger.removeHandler(h); h.close()
        rs.logger.setLevel(level); rs.logger.propagate = propagate

    def test_writes_lookup_lines_to_the_file(self, tmp_path):
        path = rs.enable_diagnostics_log(str(tmp_path / "diag.log"))
        rs.logger.info("NOT_FOUND  %s | %s", "12 King St | Ottawa", "search returned no realtor.ca links")
        for h in rs.logger.handlers:
            h.flush()
        text = open(path, encoding="utf-8").read()
        assert "NOT_FOUND  12 King St | Ottawa | search returned no realtor.ca links" in text

    def test_is_idempotent_for_a_path(self, tmp_path):
        target = str(tmp_path / "diag.log")
        n = len(rs.logger.handlers)
        assert rs.enable_diagnostics_log(target) == rs.enable_diagnostics_log(target) == target
        assert len(rs.logger.handlers) == n + 1

    def test_stays_out_of_the_console(self, tmp_path):
        rs.enable_diagnostics_log(str(tmp_path / "diag.log"))
        assert rs.logger.propagate is False and rs.logger.level == logging.INFO
