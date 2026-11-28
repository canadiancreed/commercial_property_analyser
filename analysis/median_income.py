"""CMHC median renter household income — loader, importer and market matcher.

The MLI Select affordability test needs each market's median renter household
income (CMHC publishes it as an XLSX linked on the MLI Select page). Nothing here is
hardcoded: ``import_income_file`` reads the spreadsheet, stores it as the
``median_renter_income`` app_data document with its data year and file name, and
``match_market`` looks a listing's market up in that document:

  level "exact"              the listing's city is itself a centre in the file
  level "comparable_centre"  the city's parent CMA/CA (StatCan crosswalk) is in the file
  level "provincial"         only the province row matched
  None                       no data (file not imported, or nothing matched)

The XLSX is parsed with the standard library (zipfile + ElementTree) so the app and
the frozen .exe gain no dependency. The parser locates the header row by looking for
a "median" income column and a geography column, so it tolerates CMHC moving columns;
it raises ``IncomeFileError`` with a clear message when it can't find them.
"""
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import date

from models.constants import PROVINCE_NAME_TO_CODE, CANADIAN_PROVINCES

DOC_NAME = "median_renter_income"
_store = None
_cache = None
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


class IncomeFileError(ValueError):
    pass


def set_store(store):
    global _store, _cache
    _store = store
    _cache = None


def reset_cache():
    global _cache
    _cache = None


def norm_name(name) -> str:
    """Lowercase, punctuation dropped, whitespace collapsed (same fold as the vacancy
    resolver, so 'St. John's' == 'St Johns')."""
    s = (name or "").strip().lower()
    s = "".join(ch for ch in s if ch.isalnum() or ch.isspace())
    return " ".join(s.split())


def norm_province(province) -> str:
    p = (province or "").strip()
    if p.upper() in CANADIAN_PROVINCES:
        return p.upper()
    return PROVINCE_NAME_TO_CODE.get(p.lower(), "")


def load_income_data(force_reload: bool = False):
    """The imported income document, or None when no file has been imported."""
    global _cache
    if _cache is not None and not force_reload:
        return _cache or None
    doc = {}
    if _store is not None:
        try:
            doc = _store.read_app_data(DOC_NAME) or {}
        except Exception:
            doc = {}
    _cache = doc if (doc.get("centres") or doc.get("provinces")) else {}
    return _cache or None


def _crosswalk_parent_centre(city, prov):
    """(CMA/CA name, province) of the city's parent census area, or None."""
    from analysis import vacancy_resolver as vr
    try:
        xw = vr._load_crosswalk()
    except Exception:
        return None
    code = vr._lookup_csd(xw, city, prov)
    if code is None:
        return None
    csd = xw.get("csd", {}).get(code, {})
    cma = csd.get("cma_ca_code")
    if cma is None:
        return None
    entry = xw.get("cma_ca", {}).get(str(cma))
    return (entry.get("name"), prov) if isinstance(entry, dict) else None


def match_market(city, province, data=None):
    """Resolve a listing's median renter income. Returns a dict
    {income, level, centre, province, data_year, source} or None (no data)."""
    data = data if data is not None else load_income_data()
    if not data:
        return None
    prov = norm_province(province)
    centres = data.get("centres") or {}
    meta = data.get("_meta") or {}

    def _hit(entry, level):
        return {"income": float(entry["income"]), "level": level,
                "centre": entry.get("name"), "province": prov,
                "data_year": meta.get("data_year"), "source": meta.get("file")}

    entry = centres.get(f"{norm_name(city)}|{prov}")
    if entry:
        return _hit(entry, "exact")
    parent = _crosswalk_parent_centre(city, prov)
    if parent:
        entry = centres.get(f"{norm_name(parent[0])}|{prov}")
        if entry:
            return _hit(entry, "comparable_centre")
    entry = (data.get("provinces") or {}).get(prov)
    if entry:
        return _hit({"income": entry["income"], "name": f"{prov} (provincial)"}, "provincial")
    return None


# ── XLSX import ────────────────────────────────────────────────────────────

def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _read_xlsx_rows(path: str) -> list:
    """All rows of the first worksheet as lists of str/float/None."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
        sheets = sorted(n for n in z.namelist()
                        if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
        if not sheets:
            raise IncomeFileError("No worksheet found in the XLSX.")
        root = ET.fromstring(z.read(sheets[0]))
    rows = []
    for row in root.iter(f"{{{_NS['m']}}}row"):
        cells = {}
        for c in row.findall("m:c", _NS):
            t = c.get("t")
            v = c.find("m:v", _NS)
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{{{_NS['m']}}}t"))
            elif v is not None and v.text is not None:
                try:
                    val = float(v.text)
                except ValueError:
                    val = v.text
            else:
                val = None
            cells[_col_index(c.get("r"))] = val
        if cells:
            width = max(cells) + 1
            rows.append([cells.get(i) for i in range(width)])
    return rows


_GEO_HEADER = re.compile(r"centre|center|geograph|market|cma|area|region|municipal|city", re.I)
_PROV_HEADER = re.compile(r"^\s*(prov|province|province/territory)\b", re.I)
_YEAR = re.compile(r"\b(20\d\d)\b")


def _to_number(v):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.replace("$", "").replace(",", "").strip()
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _province_of(label):
    """Province code if the label names a province/territory, else ''."""
    s = (label or "").strip()
    if s.upper() in CANADIAN_PROVINCES:
        return s.upper()
    return PROVINCE_NAME_TO_CODE.get(s.lower(), "")


def _strip_geo_suffix(name: str) -> str:
    """'Kingston (CMA)' / 'Kingston CMA' / 'Kingston, ON' -> 'Kingston'."""
    s = re.sub(r"\((CMA|CA|CY|CSD|T|C|ON|BC|AB|SK|MB|QC|NB|NS|PE|NL|YT|NT|NU)\)", "", name)
    s = re.sub(r"\b(CMA|CA)\b\s*$", "", s.strip())
    s = re.sub(r",\s*[A-Z]{2}\s*$", "", s.strip())
    return s.strip()


def parse_income_rows(rows: list, file_name: str = "", year=None) -> dict:
    """Build the income document from worksheet rows (see module docstring)."""
    header_i = geo_col = inc_col = prov_col = None
    for i, row in enumerate(rows[:40]):
        texts = [str(c) if c is not None else "" for c in row]
        inc = [j for j, t in enumerate(texts) if re.search(r"median", t, re.I)]
        geo = [j for j, t in enumerate(texts) if _GEO_HEADER.search(t) and j not in inc]
        if inc and geo:
            header_i, inc_col, geo_col = i, inc[-1], geo[0]
            prov = [j for j, t in enumerate(texts) if _PROV_HEADER.search(t)]
            prov_col = prov[0] if prov else None
            if prov_col == geo_col:
                prov_col = None
            break
    if header_i is None:
        raise IncomeFileError(
            "Could not find the header row (needs a 'median' income column and a "
            "geography column such as 'Centre').")

    if year is None:
        blob = " ".join(str(c) for r in rows[:header_i + 1] for c in r if c is not None)
        years = _YEAR.findall(blob) or _YEAR.findall(os.path.basename(file_name))
        year = int(max(years)) if years else None

    from analysis import vacancy_resolver as vr
    try:
        xw = vr._load_crosswalk()
        cma_prov = {}
        for e in (xw.get("cma_ca") or {}).values():
            cma_prov.setdefault(norm_name(e.get("name")), set()).add(e.get("province"))
    except Exception:
        cma_prov = {}

    centres, provinces, skipped = {}, {}, []
    current_prov = ""
    for row in rows[header_i + 1:]:
        name = row[geo_col] if geo_col < len(row) else None
        income = _to_number(row[inc_col]) if inc_col < len(row) else None
        if not isinstance(name, str) or not name.strip():
            continue
        label = name.strip()
        as_prov = _province_of(label)
        if as_prov:
            current_prov = as_prov
            if income:
                provinces[as_prov] = {"income": income, "name": label}
            continue
        if not income:
            continue
        prov = ""
        if prov_col is not None and prov_col < len(row):
            prov = _province_of(str(row[prov_col] or ""))
        if not prov:
            m = re.search(r"\(([A-Z]{2})\)|,\s*([A-Z]{2})\s*$", label)
            if m:
                prov = _province_of(m.group(1) or m.group(2))
        clean = _strip_geo_suffix(label)
        if not prov:
            cands = cma_prov.get(norm_name(clean)) or set()
            if len(cands) == 1:
                prov = next(iter(cands))
            elif current_prov:
                prov = current_prov
        if not prov:
            skipped.append(label)
            continue
        centres[f"{norm_name(clean)}|{prov}"] = {"income": income, "name": clean,
                                                 "province": prov, "label": label}
    if not centres and not provinces:
        raise IncomeFileError("Header found but no income rows could be read.")
    return {
        "_meta": {
            "description": "CMHC median renter household income (before tax), by centre — "
                           "drives the MLI Select affordability test (analysis/mli_screen.py).",
            "source": "Canada Mortgage and Housing Corporation (MLI Select page)",
            "file": os.path.basename(file_name),
            "data_year": year,
            "imported_at": date.today().isoformat(),
            "centres": len(centres), "provinces": len(provinces),
            "unplaced_rows": skipped[:50],
        },
        "centres": centres,
        "provinces": provinces,
    }


def import_income_file(store, path: str, year=None) -> dict:
    """Parse the CMHC XLSX at ``path`` and store it as the income document."""
    doc = parse_income_rows(_read_xlsx_rows(path), file_name=path, year=year)
    store.write_app_data(DOC_NAME, doc)
    reset_cache()
    return doc
