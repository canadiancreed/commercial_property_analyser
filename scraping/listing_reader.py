"""Read a realtor.ca listing page — through the ``realtor_extractor`` module.

v6.0.0: every realtor.ca listing page this application reads goes through the
owner's ``realtor_extractor`` package (installed with
``pip install -e D:\\Code\\realtor_dor_ca_page_data_extractor``). The Playwright code
that used to open the page in Firefox and pick values out of it with CSS selectors
and body-text regexes is gone; this module is the one adapter between the
extractor's output and the application's own listing fields.

Two layers:

  * ``listing_from_extract(data)`` — pure. Maps the extractor's dict (price,
    address, MLS number, detail sections, units estimate, income read from the
    description) onto a ``ListingData``. No browser, no network; unit-tested.
  * ``ListingReader`` — opens the page with the extractor's own browser
    (``read(url)``) or parses page source the user pasted (``read_html``).
    Never raises: a failure comes back as an outcome plus the reason.

``build_import_record`` turns a ``ListingData`` into a stored property record for
the "add from a realtor.ca URL" option of both front-ends.

The extractor is imported lazily so the application still starts without it.
"""
import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from models.constants import CANADIAN_PROVINCES, PROVINCE_NAME_TO_CODE

OUTCOME_FOUND     = "found"
OUTCOME_NOT_FOUND = "not_found"
OUTCOME_BLOCKED   = "blocked"

# Square footage used when a listing does not post a floor/building area.
DEFAULT_SQFT = 5000.0

# How long the price check waits for a listing to appear before treating the
# candidate as gone (the extractor's own default, used for a single import, is
# longer so a verification step can be completed by hand).
PRICE_CHECK_CHALLENGE_WAIT_S = 30.0

SQFT_PER_SQM = 10.7639

INSTALL_HINT = (r"pip install -e D:\Code\realtor_dor_ca_page_data_extractor")


@dataclass
class ListingData:
    """What the application takes from one realtor.ca listing page.

    Fields the listing does not post stay empty / None, except ``total_sq_ft``,
    which falls back to DEFAULT_SQFT (``sqft_posted`` says which it is).
    ``address`` is the street only; city and province are separate, as stored.
    """
    outcome:          str             = OUTCOME_BLOCKED
    reason:           str             = ""
    listing_url:      str             = ""
    address:          str             = ""
    city:             str             = ""
    province:         str             = ""
    asking_price:     Optional[float] = None   # rounded up to the next $1,000
    price_posted:     Optional[float] = None   # the price exactly as the listing shows it
    mls_number:       str             = ""
    floors:           Optional[int]   = None
    property_taxes:   Optional[float] = None
    total_sq_ft:      float           = DEFAULT_SQFT
    sqft_posted:      bool            = False
    listing_date:     str             = ""
    listing_date_read: bool           = True   # False: no time on site found, so today was used
    property_type:    Optional[str]   = None   # one of models.constants.PROPERTY_TYPES, or None
    type_basis:       str             = ""     # what on the listing the type was read from
    units:            int             = 0
    unit_mix:         dict            = field(default_factory=dict)   # UnitMix field -> count
    units_confidence: str             = ""     # stated | estimated | assumed | unknown
    units_summary:    str             = ""
    income_summary:   str             = ""     # rents / NOI the listing states (not applied)
    raw:              dict            = field(default_factory=dict, repr=False)

    @property
    def found(self) -> bool:
        return self.outcome == OUTCOME_FOUND


# ── Pure helpers ─────────────────────────────────────────────────────────────

_POSTAL_RE = re.compile(r"\b[A-Za-z]\d[A-Za-z]\s*\d[A-Za-z]\d\b")
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_TIME_ON_RE = re.compile(r"(\d+)\s*\+?\s*(minute|hour|day|week|month|year)s?", re.IGNORECASE)
_TIME_ON_LABEL_RE = re.compile(r"time\s+on\s+realtor", re.IGNORECASE)
_BRACKETED_RE = re.compile(r"\s*\([^)]*\)?")

_TAX_LABEL_RE     = re.compile(r"\btax", re.IGNORECASE)
_STOREYS_LABEL_RE = re.compile(r"^\s*(?:number of\s+)?(?:storeys?|stories|floors)\s*$", re.IGNORECASE)
# Building / floor area labels, most specific first. Land and lot sizes are excluded.
_AREA_LABEL_RES = [re.compile(p, re.IGNORECASE) for p in (
    r"^\s*(?:total\s+)?(?:building|floor)\s+(?:area|space|size)",
    r"square\s+footage",
    r"total\s+finished\s+area",
    r"(?:interior|finished)\s+(?:floor\s+)?(?:area|size|space)|size\s+interior",
    r"^\s*(?:total\s+)?(?:area|size)\s*$",
)]
_LAND_LABEL_RE = re.compile(r"\b(?:land|lot|acre|frontage|depth)\b", re.IGNORECASE)


def _to_float(text) -> Optional[float]:
    m = _NUMBER_RE.search(str(text or ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def flatten_details(details) -> list:
    """Every (label, value) pair in the extractor's nested ``details`` sections, in
    page order. Section and sub-section headers are dropped; only leaf values kept."""
    out = []

    def walk(node):
        if not isinstance(node, dict):
            return
        for label, value in node.items():
            if isinstance(value, dict):
                walk(value)
            elif value is not None and str(value).strip():
                out.append((str(label), str(value).strip()))
    walk(details)
    return out


def _first_value(pairs, label_re, exclude_re=None) -> Optional[str]:
    for label, value in pairs:
        if label_re.search(label) and not (exclude_re and exclude_re.search(label)):
            return value
    return None


def parse_taxes(pairs) -> Optional[float]:
    """Annual property taxes in dollars, or None when the listing posts none."""
    return _to_float(_first_value(pairs, _TAX_LABEL_RE))


def parse_storeys(pairs) -> Optional[int]:
    """Number of storeys (→ floors), rounded down, or None."""
    val = _to_float(_first_value(pairs, _STOREYS_LABEL_RE))
    return int(val) if val and val >= 1 else None


def parse_area(text) -> Optional[float]:
    """A floor area in sq ft from text such as '2,500 sqft', '1,000 - 2,000 sqft'
    (midpoint) or '232.3 m2' (converted). None when no number is present."""
    text = str(text or "")
    nums = [float(n.replace(",", "")) for n in _NUMBER_RE.findall(text)]
    # "m2" reads as the number 2 — drop a trailing exponent digit of a metric unit.
    metric = bool(re.search(r"\bm\s*(?:2|²)|sq\.?\s*m\b|square\s+met", text, re.IGNORECASE))
    if metric and re.search(r"m\s*2\s*$", text.strip(), re.IGNORECASE) and len(nums) > 1:
        nums = nums[:-1]
    if not nums:
        return None
    is_range = len(nums) >= 2 and re.search(r"\d\s*(?:-|–|to)\s*\d", text)
    value = (nums[0] + nums[1]) / 2 if is_range else nums[0]
    if value <= 0:
        return None
    return value * SQFT_PER_SQM if metric else value


def parse_sqft(pairs) -> Optional[float]:
    """Building / floor area in sq ft from the detail sections, or None when the
    listing posts none (the caller then uses DEFAULT_SQFT)."""
    for label_re in _AREA_LABEL_RES:
        area = parse_area(_first_value(pairs, label_re, exclude_re=_LAND_LABEL_RE))
        if area:
            return area
    return None


def time_on_realtor_text(data, pairs) -> str:
    """The listing's 'Time on REALTOR.ca' value. The extractor reports it as its own
    field on some listings and only as a row of the details table on others, so
    both places are read."""
    for text in ((data or {}).get("time_on_realtor"), _first_value(pairs, _TIME_ON_LABEL_RE)):
        if text and _TIME_ON_RE.search(str(text)):
            return str(text)
    return ""


def parse_time_on_realtor(text, today: date = None) -> str:
    """The listing date, counted back from today by realtor.ca's 'Time on REALTOR.ca'
    value: '9 days' read on 2026-12-11 is a listing date of 2026-12-02.

    Minutes / hours → today; days / weeks / months / years are counted back from
    today (×1, ×7, ×30, ×365). Falls back to today when the value is absent or
    unreadable. ISO date string."""
    today = today or date.today()
    m = _TIME_ON_RE.search(str(text or ""))
    if not m:
        return today.isoformat()
    n, unit = int(m.group(1)), m.group(2).lower()
    if unit in ("minute", "hour"):
        return today.isoformat()
    return (today - timedelta(days={"day": 1, "week": 7, "month": 30, "year": 365}[unit] * n)).isoformat()


def _province_code(text) -> str:
    """Two-letter province code from a code or a province name, else ''. realtor.ca
    writes 'Newfoundland & Labrador'; the '&' is read as 'and'."""
    text = (text or "").strip()
    if text.upper() in CANADIAN_PROVINCES:
        return text.upper()
    name = re.sub(r"\s+", " ", text.lower().replace("&", " and ").replace(".", "")).strip()
    return PROVINCE_NAME_TO_CODE.get(name, "")


# ── Capitalisation of names ──────────────────────────────────────────────────
# A name is never saved all in capitals or all in lower case. Only a word written
# entirely one way is changed; a word already in mixed case ("McDonald") is kept.

_COMPASS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW"}
# Small words that stay lower case inside a name ("Niagara-on-the-Lake",
# "Rue de l'Église"), but not as its first word ("The Nation").
_SMALL_WORDS = {"on", "the", "of", "and", "de", "du", "des", "sur", "en", "aux"}
_ORDINAL_RE = re.compile(r"^(\d+)(st|nd|rd|th|e|er|re)$", re.IGNORECASE)


def _cap_piece(piece: str) -> str:
    """One run of letters between hyphens, slashes or apostrophes, capitalised."""
    low = piece.lower()
    if len(low) > 3 and low.startswith("mc"):
        return "Mc" + low[2:].capitalize()
    return low.capitalize()


def _cap_apostrophes(word: str) -> str:
    """JOHN'S → John's, O'BRIEN → O'Brien, L'ASSOMPTION → L'Assomption."""
    parts = re.split(r"(['’])", word)
    out = [_cap_piece(parts[0])]
    for i in range(1, len(parts) - 1, 2):
        before, after = parts[i - 1], parts[i + 1]
        letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", before)
        out.append(parts[i])
        out.append(_cap_piece(after) if len(letters) == 1 and len(after) > 1 else after.lower())
    return "".join(out)


def _cap_word(word: str, first: bool, street: bool) -> str:
    letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", word)
    if not letters:
        return word
    m = _ORDINAL_RE.match(word)
    if m:                                             # 2ND → 2nd
        return m.group(1) + m.group(2).lower()
    if any(ch.isdigit() for ch in word):              # 12A, B2: unit numbers, left alone
        return word
    if not (letters.isupper() or letters.islower()):  # already mixed case
        return word
    if street and letters.upper() in _COMPASS and letters == word.strip(".,"):
        return word.upper()                           # NW, e → E
    if street and len(letters) == 1:
        return word.upper()                           # a unit letter
    bits = re.split(r"([-/])", word)
    out = []
    for i, bit in enumerate(bits):
        if bit in ("-", "/") or not bit:
            out.append(bit)
        elif bit.lower().strip(".,") in _SMALL_WORDS and not (first and i == 0):
            out.append(bit.lower())
        else:
            out.append(_cap_apostrophes(bit))
    return "".join(out)


def tidy_name(text, street: bool = False) -> str:
    """A street or city name with no word left all in capitals or all in lower case:
    'ST. JOHN'S' → 'St. John's', '161 CASEY Street' → '161 Casey Street',
    'niagara-on-the-lake' → 'Niagara-on-the-Lake'. On a street, compass points
    (NW, E) and single unit letters are kept in capitals."""
    words = str(text or "").split()
    return " ".join(_cap_word(w, i == 0, street) for i, w in enumerate(words))


# Street types are saved in their short form, as the portfolio writes them.
_STREET_TYPE_ABBR = {
    "street": "St", "avenue": "Ave", "road": "Rd", "drive": "Dr", "boulevard": "Blvd",
    "crescent": "Cres", "court": "Crt", "place": "Pl", "square": "Sq", "terrace": "Terr",
    "circle": "Cir", "highway": "Hwy", "parkway": "Pkwy", "heights": "Hts",
    "gardens": "Gdns", "expressway": "Expy", "freeway": "Fwy",
}
# Words that end a street name without a shorter form of their own. Knowing them
# stops an earlier word being taken for the type ("5 Court Lane" keeps "Court").
_STREET_TYPE_OTHER = {"lane", "row", "hill", "way", "trail", "line", "close", "gate",
                      "grove", "walk", "path", "mews", "ridge", "bend", "common", "crossing"}
_STREET_TYPES = (set(_STREET_TYPE_ABBR) | {v.lower() for v in _STREET_TYPE_ABBR.values()}
                 | _STREET_TYPE_OTHER)
_DIRECTION_ABBR = {"north": "N", "south": "S", "east": "E", "west": "W",
                   "northeast": "NE", "northwest": "NW", "southeast": "SE", "southwest": "SW"}
_UNIT_MARKER_RE = re.compile(r"^(?:unit|suite|ste|apt|apartment|#\w*|\d+\w?)$", re.IGNORECASE)
_NUMBER_RANGE_RE = re.compile(r"^\d+[A-Za-z]?(?:[-/]\d+[A-Za-z]?)+$")


def _bare(word: str) -> str:
    return word.strip(".,").lower()


def order_house_numbers(street: str) -> str:
    """House numbers joined by a slash or a hyphen become a hyphen range with the
    lower number first: '1269/1267 Main St' and '1269-1267 Main St' both become
    '1267-1269 Main St'. A fraction after the number ('12 1/2 Main St') is left
    alone."""
    text = re.sub(r"[‐-―]", "-", str(street or ""))
    text = re.sub(r"(\d[A-Za-z]?)\s*([-/])\s*(?=\d+[A-Za-z]?(?:[\s,/-]|$))", r"\1\2", text)
    words = text.split()
    for i, word in enumerate(words):
        tail = "," if word.endswith(",") else ""
        core = word.rstrip(",")
        if not _NUMBER_RANGE_RE.match(core):
            continue
        if "/" in core and "-" not in core and i > 0 and words[i - 1][:1].isdigit():   # 12 1/2
            continue
        parts = sorted(re.split(r"[-/]", core), key=lambda p: (int(re.match(r"\d+", p).group()), p))
        words[i] = (parts[0] if parts[0] == parts[-1] else f"{parts[0]}-{parts[-1]}") + tail
    return " ".join(words)


def _abbreviate_segment(words: list) -> list:
    """One street ('138 King Street West') with its type and trailing compass
    point in short form ('138 King St W')."""
    words = list(words)
    for i, word in enumerate(words[:-1]):                 # Highway 7 → Hwy 7
        if _bare(word) == "highway" and words[i + 1][:1].isdigit():
            words[i] = "Hwy"
    at = max((i for i, w in enumerate(words) if i >= 1 and _bare(w) in _STREET_TYPES), default=None)
    if at is None or _bare(words[at - 1]) == "the":        # "12 The Boulevard"
        return words
    rest = words[at + 1:]
    if rest and not (_bare(rest[0]) in _DIRECTION_ABBR or rest[0].strip(".,").upper() in _COMPASS
                     or _UNIT_MARKER_RE.match(rest[0])):
        return words                                       # the word is part of a longer name
    short = _STREET_TYPE_ABBR.get(_bare(words[at]))
    words[at] = (short or words[at].rstrip(".")) + ("," if words[at].endswith(",") else "")
    if rest and (_bare(rest[0]) in _DIRECTION_ABBR or rest[0].strip(".,").upper() in _COMPASS):
        tail = "," if rest[0].endswith(",") else ""
        words[at + 1] = _DIRECTION_ABBR.get(_bare(rest[0]), rest[0].strip(".,").upper()) + tail
    return words


def abbreviate_street(street: str) -> str:
    """Street types and the compass point after them in short form: Street → St,
    Avenue → Ave, Road → Rd, …; 'King Street West' → 'King St W'. Each street of a
    double address ('427 Princess Street & 177 Division Street') is handled."""
    out, segment = [], []
    for word in str(street or "").split():
        if word == "&":
            out += _abbreviate_segment(segment) + [word]
            segment = []
        elif word.endswith(","):
            out += _abbreviate_segment(segment + [word])
            segment = []
        else:
            segment.append(word)
    return " ".join(out + _abbreviate_segment(segment))


def tidy_street(street: str) -> str:
    """The street line as the portfolio writes addresses: ordinary capitals
    ('161 CASEY Street' → Casey), house-number pairs as a hyphen range with the lower
    first ('1269/1267' or '1269-1267' → '1267-1269'), and short street types and compass points
    ('138 King STREET West' → '138 King St W')."""
    return abbreviate_street(order_house_numbers(tidy_name(street, street=True)))


def round_price_up(price) -> Optional[float]:
    """The asking price rounded up to the next $1,000 ($674,900 → $675,000), as the
    portfolio records prices. None when there is no usable price."""
    if not isinstance(price, (int, float)) or isinstance(price, bool) or price <= 0:
        return None
    return float(math.ceil(round(float(price), 2) / 1000.0) * 1000)


def tidy_city(city) -> str:
    """The city as the portfolio writes it: nothing in brackets, ordinary capitals
    and no punctuation.

    realtor.ca adds the neighbourhood to some cities — 'Kingston (East of Sir John
    A. Blvd)' — and writes 'ST. JOHN'S' where the portfolio holds 'St Johns'. The
    app keys rents, vacancy and city data on the plain city name. Full stops and
    apostrophes are dropped. Hyphens are part of the name and are kept
    ('Niagara-on-the-Lake'); a slash becomes a space."""
    name = tidy_name(_BRACKETED_RE.sub("", str(city or "")))
    name = re.sub(r"[‐-―]", "-", name).replace("/", " ")
    name = re.sub(r"[^\w\s-]", "", name)
    name = re.sub(r"\s*-\s*", "-", name).strip("- ")
    return " ".join(name.split())


def split_address(address, postal_address=None) -> tuple:
    """(street, city, province code) from the extractor's address fields.

    Prefers the structured postal address (streetAddress / addressLocality /
    addressRegion); otherwise reads the displayed address, which realtor.ca shows
    as '<street>' over '<city>, <Province> <postal code>'."""
    pa = postal_address if isinstance(postal_address, dict) else {}
    street = str(pa.get("streetAddress") or "").strip()
    city   = str(pa.get("addressLocality") or "").strip()
    prov   = _province_code(pa.get("addressRegion"))
    city = tidy_city(city)
    if street and city and prov:
        return tidy_street(street), city, prov

    text = _POSTAL_RE.sub("", str(address or ""))
    # Drop bracketed text from everything after the street before splitting on
    # commas: a neighbourhood in brackets can hold a comma of its own.
    head, sep, rest = text.partition("\n" if "\n" in text else ",")
    text = head + sep + _BRACKETED_RE.sub("", rest)
    parts = [p.strip() for p in re.split(r"[\n,]+", text) if p.strip()]
    if not parts:
        return street, city, prov
    tail_prov = _province_code(parts[-1])
    if not tail_prov and len(parts) >= 2:
        # "Ottawa Ontario" / "Ottawa ON" with no comma between city and province.
        words = parts[-1].split()
        for take in (3, 2, 1):
            if len(words) > take and _province_code(" ".join(words[-take:])):
                tail_prov = _province_code(" ".join(words[-take:]))
                parts[-1:] = [" ".join(words[:-take]), tail_prov]
                break
    if tail_prov:
        parts = parts[:-1]
        tail_city = parts.pop() if len(parts) >= 2 else ""
    else:
        tail_city = parts.pop() if len(parts) >= 2 else ""
    return tidy_street(street or ", ".join(parts)), (city or tidy_city(tail_city)), (prov or tail_prov)


_UNIT_FIELDS = ("bachelor", "one_br", "two_br", "three_br", "four_br", "unknown")
_BEDS_TO_FIELD = {1: "one_br", 2: "two_br", 3: "three_br"}


def map_unit_mix(units) -> dict:
    """The extractor's units estimate → UnitMix counts. Unit types the listing does
    not describe go to ``unknown`` (priced at the city-average unit rent), so the
    counts always add up to the unit count the extractor reports."""
    units = units if isinstance(units, dict) else {}
    mix = {k: 0 for k in _UNIT_FIELDS}
    for u in units.get("unit_mix") or []:
        n = int(u.get("count") or 0)
        if n <= 0:
            continue
        beds = str(u.get("bedrooms") or "").lower()
        m = re.match(r"(\d+)", beds)
        if "studio" in beds or "bachelor" in beds:
            mix["bachelor"] += n
        elif m:
            mix[_BEDS_TO_FIELD.get(int(m.group(1)), "four_br" if int(m.group(1)) >= 4 else "unknown")] += n
        else:
            mix["unknown"] += n
    count = units.get("count")
    count = int(count) if isinstance(count, (int, float)) and count > 0 else 0
    described = sum(mix.values())
    if count > described:
        mix["unknown"] += count - described
    return mix


_PLEX_RE = re.compile(r"plex\b|multi[\s-]?unit|multi[\s-]?family|apartment building", re.IGNORECASE)
# The description itself calling the building mixed, e.g. "multi-tenant commercial
# and residential property".
_MIXED_TEXT_RE = re.compile(
    r"mixed[\s-]?use|commercial\s*(?:and|&|/|\+)\s*residential|residential\s*(?:and|&|/|\+)\s*commercial",
    re.IGNORECASE)
_DWELLING_TEXT_RE = re.compile(r"\bresidential\b|\bapartments?\b|\bbedrooms?\b", re.IGNORECASE)


def map_property_type(details, units, description: str = "") -> tuple:
    """(application property type or None, what it was read from).

    Only what the listing itself says is used: the 'Property Type' / 'Building
    Type' fields, the extractor's units estimate and the description. realtor.ca's
    own 'Property Type' is often loose (a storefront with apartments above filed as
    'Industrial'), so a commercial listing that also has dwelling units is read as
    Mixed-Use. A listing that fits none of the application's types returns None and
    is left for the user to set."""
    pairs = flatten_details(details)
    ptype = _first_value(pairs, re.compile(r"^\s*property\s+type\s*$", re.IGNORECASE)) or ""
    btype = _first_value(pairs, re.compile(r"^\s*building\s+type\s*$", re.IGNORECASE)) or ""
    units = units if isinstance(units, dict) else {}
    utype = str(units.get("type") or "")
    count = units.get("count") if isinstance(units.get("count"), (int, float)) else 0
    confident = units.get("confidence") in ("stated", "estimated")
    has_dwellings = any(u.get("bedrooms") for u in (units.get("unit_mix") or []))
    seen = " / ".join(x for x in (ptype, btype, utype) if x)
    low = f"{ptype} {btype}".lower()

    commercial = None
    if re.search(r"hospitality|hotel|motel|\binn\b", low):
        commercial = "Hotel"
    elif "industrial" in low or "warehouse" in low:
        commercial = "Industrial"
    elif "retail" in low and "office" in low:
        commercial = "Retail-Office"
    elif "retail" in low:
        commercial = "Retail"
    elif "office" in low:
        commercial = "Office"

    description = str(description or "")
    if "mixed" in f"{low} {utype.lower()}":
        return "Mixed-Use", seen
    if commercial != "Hotel" and _MIXED_TEXT_RE.search(description):
        return "Mixed-Use", (seen + "; " if seen else "") + "described as commercial and residential"
    dwellings = has_dwellings or (confident and count and count >= 1
                                  and bool(_DWELLING_TEXT_RE.search(description)))
    if commercial in ("Retail", "Office", "Retail-Office", "Industrial") and dwellings:
        return "Mixed-Use", (seen + "; " if seen else "") + "dwelling units described"
    if commercial:
        return commercial, seen
    if _PLEX_RE.search(f"{ptype} {btype} {utype}") or (confident and count and count >= 2):
        return "Multi-Family", seen or f"{int(count)} units"
    return None, seen


# ── Extractor output → ListingData ───────────────────────────────────────────

def listing_from_extract(data: dict, today: date = None) -> ListingData:
    """Map one ``realtor_extractor`` listing dict onto the application's fields."""
    data = data if isinstance(data, dict) else {}
    details = data.get("details") or {}
    pairs = flatten_details(details)
    units = data.get("units") if isinstance(data.get("units"), dict) else {}
    income = data.get("income") if isinstance(data.get("income"), dict) else {}

    street, city, province = split_address(data.get("address"), data.get("postal_address"))
    area = parse_sqft(pairs)
    ptype, basis = map_property_type(details, units, data.get("description"))
    mix = map_unit_mix(units)
    price = data.get("price")
    time_on = time_on_realtor_text(data, pairs)

    return ListingData(
        outcome          = OUTCOME_FOUND,
        listing_url      = str(data.get("source_url") or ""),
        address          = street,
        city             = city,
        province         = province,
        asking_price     = round_price_up(price),
        price_posted     = float(price) if round_price_up(price) else None,
        mls_number       = str(data.get("mls_number") or "").strip(),
        floors           = parse_storeys(pairs),
        property_taxes   = parse_taxes(pairs),
        total_sq_ft      = area if area else DEFAULT_SQFT,
        sqft_posted      = bool(area),
        listing_date     = parse_time_on_realtor(time_on, today),
        listing_date_read = bool(time_on),
        property_type    = ptype,
        type_basis       = basis,
        units            = sum(mix.values()),
        unit_mix         = mix,
        units_confidence = str(units.get("confidence") or ""),
        units_summary    = str(units.get("summary") or ""),
        income_summary   = str(income.get("summary") or ""),
        raw              = data,
    )


# ── Reading a page ───────────────────────────────────────────────────────────

def _extractor():
    """The ``realtor_extractor`` module, or a RuntimeError that says how to install it."""
    try:
        import realtor_extractor
    except ImportError as exc:
        raise RuntimeError(
            "The realtor_extractor module is not installed for this Python. "
            f"Install it with:  {INSTALL_HINT}   ({exc})") from exc
    return realtor_extractor


def check_listing_url(url: str) -> tuple:
    """(clean https listing URL, "") when ``url`` is a single realtor.ca listing,
    else ("", why not). The host is parsed, so a URL that merely contains
    'realtor.ca' somewhere is rejected."""
    rx = _extractor()
    try:
        return rx.normalize_url(url), ""
    except rx.ScrapeError as exc:
        return "", str(exc)


def _failure(exc, url: str) -> ListingData:
    """A ScrapeError → outcome + reason. ``blocked`` is realtor.ca refusing the
    automated browser; 'no listing appeared' is a page that is not (or is no
    longer) a listing; anything else could not be checked."""
    text = str(exc)
    if getattr(exc, "blocked", False):
        outcome = OUTCOME_BLOCKED
    elif "no listing appeared" in text.lower() or "doesn't look like a realtor.ca listing" in text.lower():
        outcome = OUTCOME_NOT_FOUND
    else:
        outcome = OUTCOME_BLOCKED
    return ListingData(outcome=outcome, reason=text, listing_url=url or "")


class ListingReader:
    """Reads realtor.ca listing pages with one shared ``RealtorExtractor`` browser.

        with ListingReader() as reader:
            listing = reader.read(url)
            if not listing.found: ... listing.outcome, listing.reason

    ``read`` and ``read_html`` never raise for a page that cannot be read.
    """

    def __init__(self, challenge_wait: float = None):
        self._challenge_wait = challenge_wait
        self._rx = None
        self._extractor_obj = None

    def __enter__(self):
        # Nothing is imported or started here: a missing module must surface as a
        # reason from read(), not as an exception from the `with` line.
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        if self._extractor_obj is not None:
            try:
                self._extractor_obj.close()
            finally:
                self._extractor_obj = None

    def _browser(self):
        if self._rx is None:
            self._rx = _extractor()
        if self._extractor_obj is None:
            self._extractor_obj = self._rx.RealtorExtractor(challenge_wait=self._challenge_wait)
        return self._extractor_obj

    def read(self, url: str, today: date = None) -> ListingData:
        """Open the listing in the extractor's browser and map it."""
        try:
            browser = self._browser()
            return listing_from_extract(browser.scrape(url), today)
        except Exception as exc:               # ScrapeError, or the browser could not start
            if self._rx is not None and isinstance(exc, self._rx.ScrapeError):
                return _failure(exc, url)
            return ListingData(outcome=OUTCOME_BLOCKED, reason=str(exc), listing_url=url or "")

    def read_html(self, html: str, url: str = None, today: date = None) -> ListingData:
        """Map page source the user copied from their own browser. No browser used."""
        try:
            if self._rx is None:
                self._rx = _extractor()
            return listing_from_extract(self._rx.parse_html(html, url), today)
        except Exception as exc:
            if self._rx is not None and isinstance(exc, self._rx.ScrapeError):
                return _failure(exc, url or "")
            return ListingData(outcome=OUTCOME_BLOCKED, reason=str(exc), listing_url=url or "")


def read_listing(url: str) -> ListingData:
    """Read one listing and close the browser afterwards."""
    with ListingReader() as reader:
        return reader.read(url)


def read_listing_html(html: str, url: str = None) -> ListingData:
    """Read one listing from pasted page source."""
    return ListingReader().read_html(html, url)


# ── ListingData → a stored property record ───────────────────────────────────

def _mls_key(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _url_key(value) -> str:
    """The listing number in a realtor.ca URL — the same listing whatever the slug,
    scheme or trailing text."""
    m = re.search(r"/(?:real-estate|immobilier)/(\d+)", str(value or ""))
    return m.group(1) if m else ""


def find_existing(records, listing: ListingData):
    """The stored record for this listing, or None: the same MLS number, or the same
    realtor.ca listing number in its stored link. Used so that importing a listing
    already in the portfolio does not add a second copy under a differently
    written address."""
    mls, url = _mls_key(listing.mls_number), _url_key(listing.listing_url)
    for record in records or []:
        if mls and _mls_key(record.get("mls_number")) == mls:
            return record
        if url and _url_key(record.get("listing_url")) == url:
            return record
    return None


def _city_key(city) -> str:
    """A city name folded for comparison: lower case, hyphens as spaces, other
    punctuation dropped — 'St. John's' and 'St Johns' agree."""
    text = re.sub(r"[-‐-―/]", " ", str(city or "").lower())
    return " ".join(re.sub(r"[^\w\s]", "", text).split())


def portfolio_city(city, province, records) -> str:
    """The city as the portfolio already spells it, or ``city`` unchanged.

    realtor.ca writes 'St. John's' where the portfolio holds 'St Johns'. Rents and
    city data are keyed on the stored spelling, so an import adopts it: among the
    stored records for the same province whose city differs only in punctuation
    or capitals, the most used spelling wins."""
    key = _city_key(city)
    if not key:
        return city
    prov = _province_code(province)
    seen = {}
    for r in records or []:
        stored = str(r.get("city") or "").strip()
        if not stored or _city_key(stored) != key:
            continue
        if prov and _province_code(r.get("province")) not in ("", prov):
            continue
        seen[stored] = seen.get(stored, 0) + 1
    if not seen:
        return city
    return max(seen, key=lambda name: (seen[name], name == city))


def adopt_portfolio_city(listing: ListingData, records) -> ListingData:
    """Set the listing's city to the portfolio's own spelling of it (in place)."""
    listing.city = portfolio_city(listing.city, listing.province, records)
    return listing


def already_imported_message(record: dict) -> str:
    where = ", ".join(str(x) for x in (record.get("address"), record.get("city")) if x)
    mls = record.get("mls_number")
    return (f"That listing is already in the portfolio as {where}"
            + (f" (MLS {mls})" if mls else "")
            + f", {record.get('status') or 'active'}. Nothing imported. "
            "Use Edit on that record to change it.")


def import_note(listing: ListingData, analysed: bool, today: date = None) -> str:
    """The note saved on an imported record: where it came from, what was read
    from the listing and what still needs checking."""
    today = today or date.today()
    read = ["price", "MLS number"]
    if listing.price_posted and listing.asking_price and listing.price_posted != listing.asking_price:
        read[0] = f"price (listed at ${listing.price_posted:,.0f}, rounded up to ${listing.asking_price:,.0f})"
    if listing.property_taxes:
        read.append("taxes")
    read.append("sq ft" if listing.sqft_posted else f"no area posted so {DEFAULT_SQFT:,.0f} sq ft assumed")
    if listing.floors:
        read.append("storeys")
    read.append("listing date" if listing.listing_date_read
                else "no time on REALTOR.ca shown so listing date set to the import date")
    parts = [f"⚠ Imported from realtor.ca on {today.isoformat()}: {listing.listing_url}.",
             "Read from the listing: " + ", ".join(read) + "."]
    if listing.property_type:
        parts.append(f"Property type {listing.property_type} read from: {listing.type_basis}.")
    if listing.units_summary:
        conf = f" [{listing.units_confidence}]" if listing.units_confidence else ""
        parts.append(f"Units{conf}: {listing.units_summary}.")
    if listing.income_summary:
        parts.append(f"The listing states: {listing.income_summary}. Not used in the analysis; "
                     "enter it on Edit to use it.")
    verify = ["lease type"]
    verify.insert(0, "property type" if listing.property_type else "ADD property type")
    verify.insert(1, "unit count and type")
    parts.append(("Analysed with these values. " if analysed
                  else "No income analysis yet. ")
                 + "VERIFY: " + ", ".join(verify) + ".")
    return " ".join(parts)


def build_import_record(listing: ListingData, resolver=None, today: date = None) -> tuple:
    """(record, analysed) for a listing read from realtor.ca.

    When the listing gave a property type, the record is analysed straight away
    with the same financing resolution the form uses; if the analysis cannot run
    (no market rent for the city yet, a hotel without room data, …) or no type
    could be read, an incomplete record is saved for completion on Edit."""
    from analysis.analyzer import CommercialPropertyAnalyzer, build_partial_record
    from analysis.financing_config import resolve_financing, mixed_use_commercial_gfa_share
    from models.property_input import PropertyInput, UnitMix

    today = today or date.today()
    price = listing.asking_price or 0
    floors = listing.floors or 1
    mix = listing.unit_mix or {}
    unit_mix = UnitMix(floors=floors, **{k: int(mix.get(k) or 0) for k in _UNIT_FIELDS})
    fin = resolve_financing(price, listing.property_type, unit_mix.total_units,
                            commercial_gfa_share=mixed_use_commercial_gfa_share(
                                listing.property_type, floors))
    prop = PropertyInput(
        address=listing.address, mls_number=listing.mls_number, status="active",
        original_price=price, asking_price=price,
        total_sq_ft=listing.total_sq_ft, property_taxes=listing.property_taxes or 0,
        down_payment_pct=fin["down_payment_pct"], interest_rate=fin["interest_rate"],
        term_years=fin["term_years"], hold_years=fin["hold_years"],
        expense_ratio=None, lease_type="Normal", property_type=listing.property_type,
        listing_date=listing.listing_date or today.isoformat(),
        city=listing.city or None, province=listing.province or None, unit_mix=unit_mix,
    )
    record, analysed = None, False
    if listing.property_type and resolver is not None and price > 0:
        try:
            record = CommercialPropertyAnalyzer(prop, resolver).to_record()
            # Income results only exist when a rent could be resolved; without a
            # market rent for the city the record holds pricing rows alone.
            analysed = any(r.get("metric") == "NOI" for r in record.get("results") or [])
        except Exception:
            record = None                      # incomplete data for a full analysis
    if record is None:
        record = build_partial_record(prop)
    record["listing_url"] = listing.listing_url
    record["notes"] = import_note(listing, analysed, today)
    return record, analysed
