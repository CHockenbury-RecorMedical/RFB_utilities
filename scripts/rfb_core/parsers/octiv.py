#!/usr/bin/env python3
"""
rfb_core/parsers/octiv.py

Reusable loader for Octiv CSV files produced by the Octiv RF power analyser.

Each Octiv CSV contains per-sample measurements for one test cycle:
  - RF frequency (Hz)
  - RF power (W)
  - Real part of impedance (Ω)
  - Imaginary part of impedance (Ω)

The column names vary slightly across firmware versions; ``COL_CANDIDATES``
maps logical names to the ordered list of raw names to try.

Public API
----------
    COL_CANDIDATES                  : dict[str, list[str]]
    pick_col(df, candidates)        -> str | None
    looks_like_octiv(path)          -> bool
    load_octiv_csv(path, ...)       -> pd.DataFrame | None
    load_octiv_files(paths, ...)    -> pd.DataFrame
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Column candidates
# ---------------------------------------------------------------------------

#: Candidate column names for each logical measurement, in order of preference.
COL_CANDIDATES: dict[str, list[str]] = {
    "freq":  ["Frequency", "Freq", "frequency"],
    "power": ["Power1", "Power 1", "Power_1"],
    "real":  ["Real Imp 1", "Real_Imp_1", "RealImp1", "Real Impedance 1"],
    "imag":  ["Img Imp 1", "Img_Imp_1", "Imag Imp 1", "Imag_Imp_1", "ImgImp1"],
}

#: Assumed sampling rate (Hz) when building a time axis from sample index.
DEFAULT_SAMPLE_RATE: float = 100.0  # 0.01 s between samples


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def pick_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Return the first candidate that exists in *df*'s columns, else ``None``."""
    cols = set(df.columns)
    for c in candidates:
        if c in cols:
            return c
    return None


def looks_like_octiv(path: Path) -> bool:
    """Return ``True`` if *path* appears to contain Octiv columns (header-only read).

    This is a fast pre-flight check that reads only the header row.  It does
    *not* guarantee the file is valid — call :func:`load_octiv_csv` for that.
    """
    try:
        df0 = pd.read_csv(path, nrows=0, engine="python")
    except Exception:
        return False

    cols = list(df0.columns)
    # Drop unnamed/index column if present
    if cols and (str(cols[0]).startswith("Unnamed") or str(cols[0]).strip() == ""):
        cols = cols[1:]
    cols_set = {str(c).strip() for c in cols}

    has_power = bool(set(COL_CANDIDATES["power"]) & cols_set)
    has_real  = bool(set(COL_CANDIDATES["real"])  & cols_set)
    has_imag  = bool(set(COL_CANDIDATES["imag"])  & cols_set)
    return has_power and has_real and has_imag


def load_octiv_csv(
    path: Path,
    sample_rate: float = DEFAULT_SAMPLE_RATE,
) -> pd.DataFrame | None:
    """Load an Octiv CSV and return a normalized :class:`pd.DataFrame`.

    Normalized output columns
    -------------------------
    ``Frequency_Hz``   float  — measurement frequency in Hz
    ``Frequency_MHz``  float  — same value in MHz
    ``Power1_W``       float  — RF forward power
    ``RealImp_Ohm``    float  — real part of impedance
    ``ImgImp_Ohm``     float  — imaginary part of impedance
    ``sample_idx``     int    — 0-based row index within this file
    ``time_s``         float  — ``sample_idx / sample_rate``

    Returns ``None`` if the file cannot be read or lacks the required columns.
    """
    try:
        df = pd.read_csv(path, engine="python")
    except Exception:
        return None

    # Drop unnamed/index first column if present
    if df.columns.size and (
        str(df.columns[0]).startswith("Unnamed") or str(df.columns[0]).strip() == ""
    ):
        df = df.drop(columns=[df.columns[0]])

    df.columns = [str(c).strip() for c in df.columns]

    freq_col = pick_col(df, COL_CANDIDATES["freq"])
    pwr_col  = pick_col(df, COL_CANDIDATES["power"])
    real_col = pick_col(df, COL_CANDIDATES["real"])
    imag_col = pick_col(df, COL_CANDIDATES["imag"])

    if not (pwr_col and real_col and imag_col):
        return None

    freq = (
        pd.to_numeric(df[freq_col], errors="coerce")
        if freq_col
        else pd.Series(dtype=float)
    )
    pwr  = pd.to_numeric(df[pwr_col],  errors="coerce")
    real = pd.to_numeric(df[real_col], errors="coerce")
    imag = pd.to_numeric(df[imag_col], errors="coerce")

    # Auto-convert Hz → MHz when values look like Hz (median > 100 kHz)
    if freq_col and not freq.dropna().empty:
        freq_mhz = freq / 1e6 if freq.dropna().median() > 1e5 else freq.copy()
    else:
        freq_mhz = pd.Series([float("nan")] * len(pwr))

    n = len(pwr)
    sample_idx = np.arange(n)

    return pd.DataFrame(
        {
            "Frequency_Hz":  freq.values if freq_col else [float("nan")] * n,
            "Frequency_MHz": freq_mhz.values,
            "Power1_W":      pwr.values,
            "RealImp_Ohm":   real.values,
            "ImgImp_Ohm":    imag.values,
            "sample_idx":    sample_idx,
            "time_s":        sample_idx / sample_rate,
        }
    )


def load_octiv_files(
    paths: list[Path],
    sample_rate: float = DEFAULT_SAMPLE_RATE,
) -> pd.DataFrame:
    """Load multiple Octiv CSVs, attach metadata, and concatenate.

    Attaches ``unit_id``, ``run_label``, ``cycle`` columns from the filename
    when the consolidated staging naming convention is recognised.  Files that
    fail to parse are silently skipped.

    Returns an empty :class:`pd.DataFrame` if no files produce valid data.
    """
    from rfb_core.parsers.filename import parse_consolidated_name, parse_legacy_octiv_name

    all_frames: list[pd.DataFrame] = []

    for path in paths:
        df = load_octiv_csv(path, sample_rate=sample_rate)
        if df is None or df.empty:
            continue

        meta = parse_consolidated_name(path)
        if meta:
            df["unit_id"]   = meta.unit_id
            df["run_label"] = meta.run_label
            df["cycle"]     = meta.cycle if meta.cycle is not None else 1
        else:
            result = parse_legacy_octiv_name(path)
            if result:
                unit, cycle = result
                df["unit_id"]   = unit
                df["run_label"] = "unknown_run1"
                df["cycle"]     = cycle
            else:
                df["unit_id"]   = path.stem
                df["run_label"] = "unknown"
                df["cycle"]     = 1

        all_frames.append(df)

    if not all_frames:
        return pd.DataFrame()

    return pd.concat(all_frames, ignore_index=True)
