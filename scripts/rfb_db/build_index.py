#!/usr/bin/env python3
"""
build_index.py

Build or refresh the SQLite unit-history index from a staging directory.

Usage:
    python scripts/rfb_db/build_index.py

Edit constants in CONFIG section below for your environment.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# Ensure scripts/ is importable when launched from repo root.
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent
_SCRIPTS = _HERE.parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from rfb_db.unit_index import UnitIndex


# ---------------------------------------------------------------------------
# CONFIG (constant-driven)
# ---------------------------------------------------------------------------
DEFAULT_STAGING_DIR = Path(r"O:\Operations\Christian\NCMR-1044\M5118\staging")
DEFAULT_DB_PATH = _HERE / "rfb_unit_index.db"
EXPORT_SUMMARY_CSV = True
SUMMARY_CSV_NAME = "unit_index_summary.csv"


def main() -> None:
    staging_dir = DEFAULT_STAGING_DIR if DEFAULT_STAGING_DIR.exists() else Path(".")
    if not staging_dir.exists():
        raise SystemExit(f"Staging dir does not exist: {staging_dir}")

    print("=" * 72)
    print("BUILDING UNIT INDEX")
    print("=" * 72)
    print(f"Staging dir: {staging_dir.resolve()}")
    print(f"Database:    {DEFAULT_DB_PATH.resolve()}")

    with UnitIndex(db_path=DEFAULT_DB_PATH) as idx:
        n_units = idx.build_from_staging(staging_dir, clear=True)
        summary_df: pd.DataFrame = idx.summary_df()

        print(f"Indexed units: {n_units}")
        print(f"Summary rows:  {len(summary_df):,}")

        if EXPORT_SUMMARY_CSV:
            out_csv = staging_dir / SUMMARY_CSV_NAME
            idx.export_csv(out_csv)

    print("=" * 72)
    print("INDEX BUILD COMPLETE")
    print("=" * 72)


if __name__ == "__main__":
    main()
