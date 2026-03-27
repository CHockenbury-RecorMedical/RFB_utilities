#!/usr/bin/env python3
"""
rfb_core/parsers/impedance.py

Reusable interface for Bode100 transducer impedance scan CSV files.

This module wraps ``collect_impedance_scans.py`` (the authoritative parser)
and re-exports a normalised API.  When ``collect_impedance_scans`` is not
importable, a fallback pure-CSV reader handles the standard Bode100 column
format directly.

Bode100 CSV column format
--------------------------
    Frequency (Hz)          → freq_hz
    Impedance-Real(Ohm)     → real_ohm
    Impedance-Imag(Ohm)     → imag_ohm
    Impedance-absolut(Ohm)  → abs_ohm

Public API
----------
    IMPEDANCE_COLUMNS               : dict[str, str]  canonical column map
    read_impedance_csv(path)        -> pd.DataFrame | None
    load_impedance_files(paths)     -> pd.DataFrame
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# Canonical column name map (Bode100 → normalised)
# ---------------------------------------------------------------------------

IMPEDANCE_COLUMNS: dict[str, str] = {
    "Frequency (Hz)":         "freq_hz",
    "Impedance-Real(Ohm)":    "real_ohm",
    "Impedance-Imag(Ohm)":    "imag_ohm",
    "Impedance-absolut(Ohm)": "abs_ohm",
}

_REQUIRED_COLS = {"freq_hz", "real_ohm", "imag_ohm"}

# ---------------------------------------------------------------------------
# Delegate to collect_impedance_scans when available
# ---------------------------------------------------------------------------

def _ensure_data_processing_on_path() -> None:
    dp = Path(__file__).resolve().parents[3] / "data_processing"
    if str(dp) not in sys.path:
        sys.path.insert(0, str(dp))


_ensure_data_processing_on_path()

try:
    from collect_impedance_scans import read_impedance_csv as _upstream_read  # type: ignore[import-not-found]
    _DELEGATE = True
except ImportError:
    _DELEGATE = False


def read_impedance_csv(path: Path) -> pd.DataFrame | None:
    """Load a Bode100 impedance scan CSV and return a normalised DataFrame.

    Normalised columns: ``freq_hz``, ``real_ohm``, ``imag_ohm``, ``abs_ohm``
    (``abs_ohm`` may be absent for older files).

    Delegates to ``collect_impedance_scans.read_impedance_csv`` when that
    module is importable; otherwise falls back to a direct CSV read.

    Returns ``None`` if the file cannot be read or lacks the required columns.
    """
    if _DELEGATE:
        return _upstream_read(path)  # type: ignore[return-value]

    # ── Fallback implementation ───────────────────────────────────────────────
    try:
        df = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    except Exception:
        return None

    # Try canonical Bode100 column names
    rename_map = {k: v for k, v in IMPEDANCE_COLUMNS.items() if k in df.columns}
    if rename_map:
        df = df.rename(columns=rename_map)

    # Check for already-normalised column names
    if not _REQUIRED_COLS.issubset(df.columns):
        return None

    for col in ["freq_hz", "real_ohm", "imag_ohm"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if "abs_ohm" in df.columns:
        df["abs_ohm"] = pd.to_numeric(df["abs_ohm"], errors="coerce")

    return df[df["freq_hz"].notna()].reset_index(drop=True)


def load_impedance_files(paths: list[Path]) -> pd.DataFrame:
    """Load multiple impedance CSVs, attach metadata, and concatenate.

    Derives ``unit_id`` and ``run_label`` from the staging filename convention:

        ``{unit_id}_impedance.csv``           → run_label = "impedance"
        ``{unit_id}_impedance_{suffix}.csv``  → run_label = "impedance_{suffix}"

    Files that fail to parse are silently skipped.

    Returns an empty :class:`pd.DataFrame` if no files produce valid data.
    """
    all_frames: list[pd.DataFrame] = []

    for path in paths:
        df = read_impedance_csv(path)
        if df is None or df.empty:
            continue

        stem  = path.stem  # e.g. "043108_impedance" or "043108_impedance_r"
        parts = stem.split("_impedance", maxsplit=1)
        if len(parts) == 2:
            unit_id   = parts[0]
            suffix    = parts[1].lstrip("_")
            run_label = f"impedance_{suffix}" if suffix else "impedance"
        else:
            unit_id   = stem
            run_label = "impedance"

        df["unit_id"]   = unit_id
        df["run_label"] = run_label
        all_frames.append(df)

    if not all_frames:
        return pd.DataFrame()

    return pd.concat(all_frames, ignore_index=True)
