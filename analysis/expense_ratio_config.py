"""
Operating-expense ratios (the 'expense_ratios' config document) and the resolver
that picks the ratio for a listing.

The ratio is RESOLVED EVERY TIME a listing is analysed — it is never stored on the
record as an input. So changing a percentage in Settings moves every listing of
that type on the next analysis, and changing a listing's type or lease picks up the
new ratio with no extra step. The only thing a record may carry is a deliberate
per-listing override (``expense_ratio``), which is honoured and labelled as such.

Resolution order:
  1. the listing's own override, if one was entered;
  2. the NNN ratio, for a listing tagged NNN that has its OWN commercial rent — a rent
     entered on a listing tagged NNN is taken as net. A tagged listing priced at the
     city average ignores the tag: city averages are gross, so the landlord's costs are
     still inside that rent. Never Multi-Family / Residential (Ontario RTA 2006:
     residential maintenance obligations are non-waivable, so a net lease tag can only
     describe a commercial lease);
  3. the ratio for the listing's property type;
  4. the 'untyped' ratio, for a listing with no type yet (or a type with no entry).

No percentage lives in this module: the shipped defaults are data/seeds/expense_ratios.py
and the live values are the DB `config` table (v5.0.0 pattern; a store-less caller
falls back to the embedded seed).
"""
from dataclasses import dataclass
from typing import Optional

_CONFIG_NAME = "expense_ratios"

_REQUIRED_KEYS = ("by_type", "nnn", "untyped", "ranges")

# Types whose expense ratio a NNN lease tag must not collapse (see module docstring).
RESIDENTIAL_TYPES = frozenset({"multi-family", "residential"})

MIXED_USE_TYPES = frozenset({"mixed-use", "mixed_use"})

_store = None
_cache = None


class ExpenseRatioConfigError(RuntimeError):
    pass


def set_store(store):
    """Route expense-ratio reads through a DataStore's `config` table. Pass None to
    revert to the embedded seed (tests / CLI without a store)."""
    global _store, _cache
    _store = store
    _cache = None


def _is_ratio(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1


def validate(data: dict) -> None:
    """Raise ExpenseRatioConfigError unless ``data`` is a usable expense-ratio document."""
    if not isinstance(data, dict):
        raise ExpenseRatioConfigError("Expense-ratio config must be an object.")
    missing = [k for k in _REQUIRED_KEYS if k not in data]
    if missing:
        raise ExpenseRatioConfigError(
            f"Expense-ratio config is missing required key(s): {', '.join(missing)}")
    if not isinstance(data["by_type"], dict) or not data["by_type"]:
        raise ExpenseRatioConfigError("Expense-ratio config 'by_type' must list at least one type.")
    bad = [k for k, v in data["by_type"].items() if not _is_ratio(v)]
    bad += [k for k in ("nnn", "untyped") if not _is_ratio(data[k])]
    if bad:
        raise ExpenseRatioConfigError(
            f"Expense ratio must be a fraction from 0 up to (not including) 1: {', '.join(bad)}")
    if not isinstance(data["ranges"], dict):
        raise ExpenseRatioConfigError("Expense-ratio config 'ranges' must be an object.")
    for k, pair in data["ranges"].items():
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                or not all(_is_ratio(x) for x in pair) or pair[0] > pair[1]):
            raise ExpenseRatioConfigError(
                f"Expense-ratio range for '{k}' must be [low, high] fractions with low <= high.")


def load_expense_ratio_config(force_reload: bool = False) -> dict:
    global _cache
    if _cache is not None and not force_reload:
        return _cache
    if _store is not None:
        data = _store.read_config(_CONFIG_NAME)
    else:
        from data import seeds
        import copy
        data = copy.deepcopy(seeds.CONFIG_DEFAULTS.get(_CONFIG_NAME) or {})
    validate(data)
    _cache = data
    return data


def save_expense_ratio_config(data: dict) -> dict:
    """Validate and persist the document (Settings editor), then drop the cache so the
    next analysis reads the new values. Without a store the document is kept in memory
    only (tests)."""
    global _cache
    validate(data)
    if _store is not None:
        _store.write_config(_CONFIG_NAME, data)
        _cache = None
    else:
        _cache = data
    return data


def _type_key(property_type) -> str:
    return (property_type or "").strip().lower()


def uses_nnn(property_type, lease_type, own_rent) -> bool:
    """True when the NNN ratio applies: tagged NNN, a commercial type, and the listing
    has its own (net) commercial rent rather than the gross city average."""
    return (bool(own_rent)
            and (lease_type or "").strip().upper() == "NNN"
            and _type_key(property_type) not in RESIDENTIAL_TYPES)


@dataclass(frozen=True)
class ExpenseRatioResolution:
    rate:   float
    source: str            # "override" | "nnn" | "type" | "untyped"
    key:    Optional[str]  # the config key the rate / warning range came from

    @property
    def label(self) -> str:
        """Short provenance for the report row and the stored record."""
        if self.source == "override":
            return "override"
        if self.source == "nnn":
            return "NNN lease"
        if self.source == "type":
            return "type default"
        return "no type set"


def resolve(property_type, lease_type=None, override=None,
            own_rent=False) -> ExpenseRatioResolution:
    """The expense ratio to apply to a listing, and where it came from. ``own_rent`` says
    the listing has its own commercial rent (see ``uses_nnn``)."""
    cfg = load_expense_ratio_config()
    key = _type_key(property_type)
    nnn = uses_nnn(property_type, lease_type, own_rent)
    range_key = "nnn" if nnn else (key if key in cfg["by_type"] else None)
    if override is not None:
        return ExpenseRatioResolution(float(override), "override", range_key)
    if nnn:
        return ExpenseRatioResolution(cfg["nnn"], "nnn", "nnn")
    if key in cfg["by_type"]:
        return ExpenseRatioResolution(cfg["by_type"][key], "type", key)
    return ExpenseRatioResolution(cfg["untyped"], "untyped", None)


def default_for(property_type, lease_type=None, own_rent=False) -> float:
    """The Settings ratio for a type / lease, ignoring any per-listing override."""
    return resolve(property_type, lease_type, own_rent=own_rent).rate


def nnn_ratio() -> float:
    """The landlord's ratio under a NNN lease (also the commercial part of a
    Mixed-Use building tagged NNN)."""
    return load_expense_ratio_config()["nnn"]


def residential_component_ratio() -> float:
    """The ratio for the residential part of a Mixed-Use building — the
    'residential' type ratio, never reduced by a lease tag."""
    cfg = load_expense_ratio_config()
    return cfg["by_type"].get("residential", cfg["untyped"])


def range_for(property_type, lease_type=None, own_rent=False):
    """(low, high) outside which a ratio is flagged as unusual for the type, or None
    when the type has no configured range."""
    key = resolve(property_type, lease_type, own_rent=own_rent).key
    pair = load_expense_ratio_config()["ranges"].get(key) if key else None
    return (pair[0], pair[1]) if pair else None


def record_has_own_rent(record: dict) -> bool:
    """Record counterpart of PropertyInput.has_own_commercial_rent."""
    if record.get("commercial_rent_user_entered", record.get("rent_manually_entered", False)):
        return bool(record.get("commercial_rent") or record.get("annual_rent"))
    return bool(record.get("annual_rent_user_entered") and record.get("annual_rent")
                and _type_key(record.get("property_type")) not in MIXED_USE_TYPES)


def applied_for_record(record: dict) -> float:
    """The ratio a stored record is analysed at: the value recorded by its last
    analysis (``expense_ratio_applied`` — for Mixed-Use the blended component
    ratio), else resolved now from its type, lease and override. Never None."""
    applied = record.get("expense_ratio_applied")
    if isinstance(applied, (int, float)) and not isinstance(applied, bool):
        return applied
    return resolve(record.get("property_type"), record.get("lease_type"),
                   record.get("expense_ratio"), record_has_own_rent(record)).rate
