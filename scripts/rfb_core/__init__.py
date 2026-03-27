"""
rfb_core — Reusable RFB data pipeline library.

Sub-modules
-----------
models      Shared dataclasses: FileMeta, ScanFile, TestRun, UnitRecord.
scanners    Fast, side-effect-free file discovery for all RFB data types.
parsers/    Per-filetype parsers (octiv CSV, generator log, RFB power,
            impedance scan, HRU artifact filenames).

Quick start
-----------
    from rfb_core.scanners import scan_staging_tree
    from rfb_core.parsers.octiv import load_octiv_csv
    from rfb_core.parsers.log_file import load_log_files
    from rfb_core.parsers.rfb_file import load_rfb_files
    from rfb_core.parsers.impedance import load_impedance_files
"""
from rfb_core.models import FileMeta, ScanFile, TestRun, UnitRecord  # noqa: F401

__version__ = "0.1.0"
