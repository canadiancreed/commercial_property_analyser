"""Find a property's realtor.ca listing by web search, for the price check.

realtor.ca's own search is unreliable (wrong matches, missing listings, heavy
JS), so the price check **web-searches the address** and takes the realtor.ca
listing links from the results. We search with DuckDuckGo's HTML endpoint —
Google and Bing both CAPTCHA automated queries, DuckDuckGo does not.

v6.0.0: this module no longer reads realtor.ca pages. The listing page itself is
read by ``scraping.listing_reader`` (the owner's ``realtor_extractor`` module);
what is left here is only the search step — building the query, matching result
links to the stored address, and the Firefox session that loads the search
results page.

The search runs in Firefox with a persistent on-disk profile and a one-time
human warm-up (``open_home``) to clear any search-engine challenge.

Memory: each lookup runs in its own page that is closed afterwards, and the whole
browser context is recycled every ``recycle_every`` lookups, so a long sweep does
not grow until it hangs.
"""

import logging
import os
import random
import re
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote_plus

from core.address import _display_address, _parse_address_sort
from models.constants import CANADIAN_PROVINCES
from scraping.firefox_launcher import launch_persistent_firefox

logger = logging.getLogger(__name__)

_PROVINCE_TOKENS = {p.lower() for p in CANADIAN_PROVINCES}

# Persistent browser profile — cookies and any solved challenge survive between
# runs, which makes realtor.ca's Akamai bot manager (and search-engine consent) less
# likely to re-challenge us. Lives outside the repo.
USER_DATA_DIR = os.path.join(os.path.expanduser("~"),
                             ".commercial_property_analyser", "realtor_firefox_profile")

# Firefox prefs that suppress the automation fingerprint Akamai keys on.
FIREFOX_PREFS = {
    "dom.webdriver.enabled": False,      # hides navigator.webdriver at the engine level
    "useAutomationExtension": False,
    "media.peerconnection.enabled": False,
    "intl.accept_languages": "en-CA, en",
}

# Injected before any page script runs as a belt-and-braces mask over the
# automation fingerprint (navigator.webdriver / plugins / languages).
STEALTH_INIT_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['en-CA', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
"""

# ── realtor.ca / search-engine markup (the one place to fix on breakage) ──
BASE_URL = "https://www.realtor.ca"
HOME_URL = BASE_URL + "/"

# Web-search entry point. Google and Bing both CAPTCHA automated queries;
# DuckDuckGo's HTML endpoint serves plain results without a robot wall and returns
# the current realtor.ca listing links (verified against live listings).
SEARCH_URL  = "https://html.duckduckgo.com/html/?q="
SEARCH_HOME = "https://duckduckgo.com/"

# Search-engine cookie/consent buttons (first visible is clicked). DuckDuckGo's
# HTML endpoint has none; kept harmless for other engines.
CONSENT_SELECTORS = [
    "button:has-text('Accept')",
    "button:has-text('I agree')",
]

# Collects every realtor.ca result link from a search results page, unwrapping
# the redirect wrappers search engines use (DuckDuckGo's /l/?uddg= and Google's
# /url?q=).
REALTOR_LINKS_JS = r"""
() => {
  const out = [];
  const add = (u) => { if (u && u.indexOf('realtor.ca') !== -1) out.push(u); };
  document.querySelectorAll('a[href]').forEach(a => {
    const h = a.getAttribute('href') || '';
    let m = h.match(/[?&]uddg=([^&]+)/);          // DuckDuckGo redirect
    if (m) { add(decodeURIComponent(m[1])); return; }
    m = h.match(/^\/url\?.*[?&]q=([^&]+)/);         // Google redirect
    if (m) { add(decodeURIComponent(m[1])); return; }
    if (h.indexOf('http') === 0) add(h);            // direct link
  });
  return out;
}
"""

# Search-engine "are you a robot" interstitial.
SEARCH_BLOCK_MARKERS = ("unusual traffic", "detected unusual",
                        "/sorry/index", "verify you are a human",
                        "are you a robot")

# Outcome values for FetchResult.outcome (shared with the listing reader).
from scraping.listing_reader import (   # noqa: E402
    OUTCOME_FOUND, OUTCOME_NOT_FOUND, OUTCOME_BLOCKED,
    ListingReader, PRICE_CHECK_CHALLENGE_WAIT_S,
)


@dataclass
class FetchResult:
    price:       Optional[float] = None
    outcome:     str             = OUTCOME_BLOCKED
    listing_url: str             = ""
    reason:      str             = ""   # diagnostic: why this outcome (esp. not_found/blocked)


# ── Diagnostics ────────────────────────────────────────────────────────────
# Every lookup logs why it landed on its outcome, so a "not found" can be told
# apart between a search-recall miss (no realtor.ca links surfaced) and an
# address-match rejection (listings surfaced but the strict matcher rejected
# them — e.g. a slug that names the amalgamated municipality, not the stored
# community). No logging is configured app-wide, so ``enable_diagnostics_log``
# attaches a file handler on demand; the menu batch turns it on and prints the
# path.

def enable_diagnostics_log(path: str = None) -> str:
    """Attach a file handler so per-lookup diagnostics are recorded for review.

    Idempotent for a given path (safe to call once per batch). Returns the log
    file path. Diagnostics go only to this file — they don't spam the console's
    progress dots.
    """
    if path is None:
        base = os.path.join(os.path.expanduser("~"), ".commercial_property_analyser")
        os.makedirs(base, exist_ok=True)
        path = os.path.join(base, "scraper_diagnostics.log")
    logger.setLevel(logging.INFO)
    for handler in logger.handlers:
        if getattr(handler, "_diag_path", None) == path:
            return path
    fh = logging.FileHandler(path, encoding="utf-8")
    fh.setLevel(logging.INFO)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    fh._diag_path = path
    logger.addHandler(fh)
    logger.propagate = False       # keep lookup logs out of the console
    return path


def _addr_label(address: str, city: str = "", province: str = "") -> str:
    """Compact one-line label identifying a lookup in the diagnostics log."""
    return " | ".join(part for part in
                      ((address or "").strip(), (city or "").strip(),
                       (province or "").strip()) if part)


def _diagnose_no_candidates(raw_links, address: str, city: str = "") -> str:
    """Explain why ``listing_candidates`` returned nothing for this search.

    Distinguishes a search-recall miss from an address-match rejection, and for a
    rejection lists the actual realtor.ca slugs that were rejected — which is what
    reveals patterns like the community/municipality slug mismatch.
    """
    realtor  = [h for h in (raw_links or []) if "realtor.ca" in h]
    listings = [h for h in realtor if "/real-estate/" in h]
    if not realtor:
        return "search returned no realtor.ca links (recall miss or search-engine block)"
    if not listings:
        return ("search returned %d realtor.ca link(s) but none were listing pages "
                "(/real-estate/) — only category/home pages" % len(realtor))
    slugs, seen = [], set()
    for href in listings:
        slug = _listing_slug(href)
        if slug and slug not in seen:
            seen.add(slug)
            slugs.append(slug)
    return ("%d listing link(s) found but none matched street=%r city=%r; "
            "rejected slugs: %s"
            % (len(listings), (address or "").split(",")[0].strip(), city,
               "; ".join(slugs[:6]) + (" …" if len(slugs) > 6 else "")))


def build_query(address: str, city: str = "", province: str = "") -> str:
    """Build the address text used in the search query.

    Stored addresses often omit the province (e.g. ``"24-26 Main St S,
    Alexandria"``); this appends city/province only when not already present.
    """
    addr = _display_address(address or "").strip().rstrip(",").strip()
    parts = [addr] if addr else []
    if city and city.strip().lower() not in addr.lower():
        parts.append(city.strip())
    prov = (province or "").strip().upper()
    if prov and not re.search(rf"\b{prov}\b", addr.upper()):
        parts.append(prov)
    return ", ".join(p for p in parts if p)


def search_query(address: str, city: str = "", province: str = "") -> str:
    """Full web-search query string, restricted to realtor.ca."""
    return build_query(address, city, province) + " site:realtor.ca"


# Street-word abbreviations expanded on both the stored address and the listing
# slug so matching is consistent (St↔Street, W↔West, etc.). Directionals are
# included because "King St W" must NOT match "King St E".
_ADDR_ABBR = {
    "st": "street", "str": "street", "ave": "avenue", "av": "avenue",
    "rd": "road", "dr": "drive", "blvd": "boulevard", "cres": "crescent",
    "crt": "court", "ct": "court", "pl": "place", "ln": "lane",
    "pkwy": "parkway", "hwy": "highway", "ter": "terrace", "sq": "square",
    "n": "north", "s": "south", "e": "east", "w": "west",
    "ne": "northeast", "nw": "northwest", "se": "southeast", "sw": "southwest",
}


def _norm_tokens(text: str):
    """Lowercase, strip punctuation, and expand street abbreviations to tokens."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", (text or "").lower())
    return [_ADDR_ABBR.get(w, w) for w in cleaned.split()]


def _listing_slug(href: str) -> str:
    """The {address-slug} portion of a /real-estate/{id}/{slug} href, hyphens→spaces."""
    m = re.search(r"/real-estate/\d+/([^/?#]+)", href or "")
    return m.group(1).replace("-", " ") if m else ""


def _listing_id(href: str) -> int:
    """The numeric {id} from a /real-estate/{id}/ href (higher = more recent)."""
    m = re.search(r"/real-estate/(\d+)/", href or "")
    return int(m.group(1)) if m else -1


def _slug_address(href: str):
    """Parse (street_name, number) from a listing href (kept for diagnostics)."""
    slug = _listing_slug(href)
    return _parse_address_sort(slug) if slug else ("", 0)


def _city_tokens(address: str, city: str) -> list:
    """City words to require in the slug, from an explicit city or the address.

    Uses the ``city`` argument when given, else everything after the first comma
    of the address. Province codes (ON, QC…) and digits are dropped.
    """
    src = city if (city or "").strip() else ",".join((address or "").split(",")[1:])
    return [w for w in _norm_tokens(src)
            if not w.isdigit() and w not in _PROVINCE_TOKENS]


def address_matches(address: str, href: str, city: str = "") -> bool:
    """True only if the listing slug is the SAME full address as ``address``.

    Strict on purpose: requires the exact street number, every street-name word
    (name, type, and directional), AND the city to appear in the slug, with
    abbreviations normalised on both sides. So 'King St W' won't match 'King St E',
    'Main St' won't match 'Main Ave', and '9 Main St, Athens' won't match
    '9 Main St, Uxbridge'.
    """
    slug_set = set(_norm_tokens(_listing_slug(href)))
    if not slug_set:
        return False

    # Street portion (before the first comma).
    a = _norm_tokens((address or "").split(",")[0])
    num_idx = next((i for i, w in enumerate(a) if w.isdigit()), None)
    if num_idx is None:
        return False
    number = a[num_idx]
    street = [w for w in a[num_idx + 1:] if not w.isdigit()]   # name + direction
    if not street:
        return False

    if number not in slug_set or not all(w in slug_set for w in street):
        return False

    # City must also be present, so the same street number/name in a different
    # town can't match (a wrong town is what produces absurd price deltas).
    city_words = _city_tokens(address, city)
    if city_words and not all(w in slug_set for w in city_words):
        return False
    return True


def listing_candidates(links, address: str, city: str = ""):
    """realtor.ca listing links whose full address matches, newest first.

    Only exact street+city matches are returned — never a 'close enough' listing
    or the same address in another town. Several may match (relistings reuse the
    address under new IDs), so they are ordered by listing ID descending — the
    highest ID is the most recent listing, whose price we want. Duplicates removed.
    """
    matches, seen = [], set()
    for h in links:
        if "/real-estate/" in h and address_matches(address, h, city) and h not in seen:
            seen.add(h)
            matches.append(h)
    matches.sort(key=_listing_id, reverse=True)
    return matches


class RealtorScraper:
    """Drives a persistent Firefox context, one page per lookup.

    Use as a context manager::

        with RealtorScraper() as scraper:
            result = scraper.fetch_price(address, city, province)
    """

    def __init__(self, headless: bool = False, min_delay: float = 6.0,
                 max_delay: float = 14.0, nav_timeout_ms: int = 30000,
                 user_data_dir: str = USER_DATA_DIR, recycle_every: int = 40,
                 allow_profile_reset: bool = True, listing_reader=None):
        self._headless            = headless
        self._min_delay           = min_delay
        self._max_delay           = max_delay
        self._nav_timeout_ms      = nav_timeout_ms
        self._user_data_dir       = user_data_dir
        self._recycle_every       = recycle_every
        self._allow_profile_reset = allow_profile_reset
        # Reads the realtor.ca listing page (realtor_extractor). Created on first
        # use; pass one in to share a browser or to substitute it in tests.
        self._listing_reader      = listing_reader
        self._owns_reader         = listing_reader is None
        self._pw                  = None
        self._context             = None
        self._page                = None
        self._first               = True
        self._fetch_count         = 0

    # ── lifecycle ─────────────────────────────────────────────────────────
    def _launch_context(self, detect_running: bool = True):
        """Launch a stealthy persistent Firefox context.

        Delegates the actual launch to ``launch_persistent_firefox``. If another
        Firefox already holds this profile — i.e. the scraper is already running —
        that raises ``FirefoxProfileInUseError`` with a clear message rather than
        thrashing or touching the live run; otherwise it clears stale locks and,
        only as a last resort, resets the profile (pass
        ``allow_profile_reset=False`` on the scraper to forbid even that). The
        ``detect_running`` guard is skipped on an internal recycle, which has just
        closed its own context and so can't be "already running".
        """
        ctx = launch_persistent_firefox(
            self._pw.firefox,
            self._user_data_dir,
            allow_profile_reset=self._allow_profile_reset,
            detect_running=detect_running,
            headless=self._headless,
            firefox_user_prefs=FIREFOX_PREFS,
            locale="en-CA",
            timezone_id="America/Toronto",
            viewport={"width": 1366, "height": 900},
        )
        ctx.set_default_timeout(self._nav_timeout_ms)
        ctx.add_init_script(STEALTH_INIT_JS)
        return ctx

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        try:
            self._context = self._launch_context()
            self._page = (self._context.pages[0] if self._context.pages
                          else self._context.new_page())
        except BaseException:
            # Launch failed (e.g. already running) — don't leak the Playwright
            # driver, since __exit__ won't run when __enter__ raises.
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None
            raise
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if self._listing_reader is not None and self._owns_reader:
                self._listing_reader.close()
        except Exception:
            pass
        try:
            if self._context:
                self._context.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        return False

    def _recycle(self):
        """Close and relaunch the browser context to release accumulated memory.

        Cookies persist via the on-disk profile, so no re-challenge is needed.
        """
        try:
            if self._context:
                self._context.close()
        except Exception:
            pass
        # We just closed our own context, so skip the already-running guard —
        # the profile holder it would find is the instance we are replacing.
        self._context = self._launch_context(detect_running=False)
        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()

    def open_home(self) -> bool:
        """Open the search engine; return True if it shows a robot check.

        Warm-up: with a headful, persistent-profile browser the user can clear any
        consent/CAPTCHA once by hand and the cookie carries the batch. We warm up
        on the search engine (the lookup's entry point), not realtor.ca.
        """
        try:
            self._page.goto(SEARCH_HOME, wait_until="domcontentloaded")
            time.sleep(random.uniform(1.0, 2.0))
            self._dismiss_consent()
            body = (self._page.content() or "").lower()
            return any(m in body for m in SEARCH_BLOCK_MARKERS)
        except Exception:
            return True

    # ── fetching ──────────────────────────────────────────────────────────
    def _throttle(self):
        """Human-like pause between lookups (skipped for the very first)."""
        if self._first:
            self._first = False
            return
        time.sleep(random.uniform(self._min_delay, self._max_delay))

    def _first_visible(self, selectors):
        """Return the first matching visible locator, or None."""
        for sel in selectors:
            loc = self._page.locator(sel).first
            try:
                if loc.count() and loc.is_visible():
                    return loc
            except Exception:
                continue
        return None

    def _dismiss_consent(self):
        btn = self._first_visible(CONSENT_SELECTORS)
        if btn is not None:
            try:
                btn.click(timeout=3000)
                time.sleep(random.uniform(0.6, 1.2))
            except Exception:
                pass

    def _reader(self):
        if self._listing_reader is None:
            self._listing_reader = ListingReader(challenge_wait=PRICE_CHECK_CHALLENGE_WAIT_S)
        return self._listing_reader

    def find_listing_urls(self, address: str, city: str = "", province: str = "") -> tuple:
        """Web-search the address and return (candidate realtor.ca listing URLs,
        outcome, reason). Candidates are the result links whose address matches,
        most recent listing first. With no candidates the outcome says why:
        OUTCOME_BLOCKED (search engine robot check / error) or OUTCOME_NOT_FOUND."""
        label = _addr_label(address, city, province)
        page = self._context.new_page()
        self._page = page
        try:
            page.goto(SEARCH_URL + quote_plus(search_query(address, city, province)),
                      wait_until="domcontentloaded")
            self._dismiss_consent()
            time.sleep(random.uniform(1.0, 2.0))

            body = (page.content() or "").lower()
            if any(m in body for m in SEARCH_BLOCK_MARKERS):
                logger.info("BLOCKED    %s | search engine returned a robot check", label)
                return [], OUTCOME_BLOCKED, "search engine returned a robot check"

            raw_links  = page.evaluate(REALTOR_LINKS_JS) or []
            candidates = listing_candidates(raw_links, address, city)
            if not candidates:
                # No realtor.ca listing matched → recall miss or match rejection.
                reason = _diagnose_no_candidates(raw_links, address, city)
                logger.info("NOT_FOUND  %s | %s", label, reason)
                return [], OUTCOME_NOT_FOUND, reason
            return candidates, OUTCOME_FOUND, ""
        except Exception as exc:
            logger.info("ERROR      %s | %s", label, exc)
            return [], OUTCOME_BLOCKED, "exception: %s" % exc
        finally:
            try:
                page.close()
            except Exception:
                pass

    def fetch_price(self, address: str, city: str = "",
                    province: str = "", listing_url: str = "") -> FetchResult:
        """Find the property's realtor.ca listing and read its price.

        The listing page is read by ``scraping.listing_reader`` (realtor_extractor).
        A stored ``listing_url`` is tried first; otherwise, or when that listing is
        gone (relisted under a new number), the address is web-searched and the
        matching listings are tried in turn. Never raises: any failure maps to
        OUTCOME_BLOCKED so a single bad lookup cannot abort a batch sweep.
        """
        self._throttle()
        self._fetch_count += 1
        if self._recycle_every and self._fetch_count % self._recycle_every == 0:
            self._recycle()

        label = _addr_label(address, city, province)
        try:
            reader = self._reader()
            tried = []
            if listing_url:
                tried.append(listing_url)
                result, _live = self._price_from([listing_url], reader, label)
                if result is not None:
                    return result

            # Web-search the address (restricted to realtor.ca).
            candidates, outcome, reason = self.find_listing_urls(address, city, province)
            if not candidates:
                return FetchResult(outcome=outcome, reason=reason,
                                   listing_url=listing_url or "")

            # Try the candidate listings in turn. Relistings leave stale IDs that
            # no longer show a listing, so fall through to the next until one
            # yields a price.
            todo = [c for c in candidates[:3] if c not in tried]
            result, saw_live = self._price_from(todo, reader, label)
            if result is not None:
                return result

            # Live listing page(s) loaded but no price read → unexpected layout;
            # if no candidate showed a listing → not listed.
            reason = ("matched listing(s) loaded but no price was read from the page "
                      "(possible layout change)" if saw_live else
                      "matched listing(s) no longer show a listing (stale relistings / delisted)")
            logger.info("%s  %s | %s", "NO_PRICE " if saw_live else "NOT_FOUND", label, reason)
            return FetchResult(
                outcome=OUTCOME_BLOCKED if saw_live else OUTCOME_NOT_FOUND,
                listing_url=candidates[0],
                reason=reason,
            )

        except Exception as exc:
            logger.info("ERROR      %s | %s", label, exc)
            return FetchResult(outcome=OUTCOME_BLOCKED, reason="exception: %s" % exc)

    def _price_from(self, urls, reader, label: str) -> tuple:
        """Read each listing URL in turn. Returns (FetchResult or None, saw_live):
        a FetchResult as soon as a price is read or realtor.ca blocks the browser;
        None when every URL was gone or had no price."""
        saw_live = False
        for url in urls:
            listing = reader.read(url)
            if listing.outcome == OUTCOME_BLOCKED:
                reason = listing.reason or "realtor.ca blocked the automated browser"
                logger.info("BLOCKED    %s | %s", label, reason)
                return FetchResult(outcome=OUTCOME_BLOCKED, listing_url=url, reason=reason), saw_live
            if listing.outcome != OUTCOME_FOUND:
                continue                          # stale relisting / delisted → next
            saw_live = True
            if listing.asking_price is not None:
                found_url = listing.listing_url or url
                logger.info("FOUND      %s | $%s via %s", label, int(listing.asking_price), found_url)
                return FetchResult(price=listing.asking_price, outcome=OUTCOME_FOUND,
                                   listing_url=found_url), saw_live
        return None, saw_live

    def save_debug(self, path_prefix: str):
        """Write the current page's HTML and a screenshot for diagnosis."""
        try:
            with open(path_prefix + ".html", "w", encoding="utf-8") as f:
                f.write(self._page.content() or "")
        except Exception:
            pass
        try:
            self._page.screenshot(path=path_prefix + ".png", full_page=True)
        except Exception:
            pass
