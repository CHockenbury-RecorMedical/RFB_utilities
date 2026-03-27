"""
rfb_db — Persistent unit history index for the RFB data pipeline.

The index is backed by a local SQLite database and answers questions like:
  - "What testing has been done on unit 043108?"
  - "Which units in lot M5118 have both original and debug runs?"
  - "Which units are missing impedance scan data?"

Quick start
-----------
    from pathlib import Path
    from rfb_db.unit_index import UnitIndex

    idx = UnitIndex()                            # opens/creates rfb_unit_index.db
    idx.build_from_staging(Path("...staging"))   # populate from staging tree
    df  = idx.summary_df()                       # DataFrame: one row per unit
    print(df)

    # Look up one unit
    rec = idx.get_unit("043108")
    runs = idx.get_runs("043108")

    # Find all units with impedance scans but no debug runs
    units = idx.query(has_impedance=True)
"""
from rfb_db.unit_index import UnitIndex  # noqa: F401
