"""Entry point for the commercial property analyser."""

import os
from version import __version__
from data.store import DataStore, CommercialRentLoader, ResidentialRentLoader
from analysis.rent_resolver import RentResolver
from analysis import (financing_config, screener_config, underwriting_config,
                      industrial_config, vacancy_resolver, median_income, mli_screen,
                      expense_ratio_config)
from analysis.analyzer import CommercialPropertyAnalyzer
from analysis.report_builder import run_pending_reanalysis
from form_logic import clean_address
from ui.menu import PropertyMenu

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print(f"Commercial Property Analyser v{__version__}")
    store = DataStore(seed=True)
    # v5.0.0: the DB is the single source of truth. Seed config/reference/rate/city data
    # from data/seeds on first run, then route every loader through the store.
    store.ensure_seeded()
    if store.migration_backup:   # a schema upgrade just ran — say where the safety copy is
        print(f"  Database upgraded; the previous version was saved to {store.migration_backup}")
    store.migrate_vacancy_rate_to_null()
    store.normalize_addresses(clean_address)  # one-time: strip city/province from legacy addresses
    financing_config.set_store(store)
    screener_config.set_store(store)
    underwriting_config.set_store(store)
    industrial_config.set_store(store)
    vacancy_resolver.set_store(store)
    median_income.set_store(store)
    mli_screen.set_store(store)
    expense_ratio_config.set_store(store)
    resolver = RentResolver(
        commercial_loader  = CommercialRentLoader(store),
        residential_loader = ResidentialRentLoader(store),
        data_store         = store,
    )
    # One-time re-analysis owed by a data migration (e.g. v5.11.0: expense ratios now
    # follow Settings instead of a value frozen on each record).
    if store.reanalysis_pending():
        print("  Updating stored analyses (one-time, after an upgrade)…")
        _res = run_pending_reanalysis(store, resolver, CommercialPropertyAnalyzer)
        print(f"  Re-analysed {_res['updated']}/{_res['total']} — {_res['reason']}.")
    PropertyMenu(store, resolver).run()
