"""Import CMHC's median renter household income XLSX into the DB.

Usage:
    python scripts/import_median_renter_income.py PATH_TO.xlsx [--year 2021]

The file is the "median renter income (XLSX)" linked on CMHC's MLI Select page.
It is stored as the `median_renter_income` app_data document (with its data year and
file name) and drives the MLI Select affordability test in the MLI cash-cap screen.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.store import DataStore            # noqa: E402
from analysis import median_income          # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("path", help="CMHC median renter income .xlsx")
    ap.add_argument("--year", type=int, default=None,
                    help="data year, if the file doesn't state it")
    args = ap.parse_args(argv)
    store = DataStore(seed=True)
    store.ensure_seeded()
    median_income.set_store(store)
    doc = median_income.import_income_file(store, args.path, year=args.year)
    meta = doc["_meta"]
    print(f"Imported {meta['centres']} centres and {meta['provinces']} provinces "
          f"from {meta['file']} (data year: {meta['data_year'] or 'not stated'}).")
    if meta["unplaced_rows"]:
        print(f"  {len(meta['unplaced_rows'])} row(s) skipped — province unknown: "
              + ", ".join(meta["unplaced_rows"][:10]))
    if not meta["data_year"]:
        print("  ⚠  No data year found in the file — re-run with --year YYYY.")


if __name__ == "__main__":
    main()
