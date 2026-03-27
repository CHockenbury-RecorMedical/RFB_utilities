#!/usr/bin/env python3
"""
rfb_core/parsers/rfb_file.py

Reusable parser for raw ``.RFB`` power data files produced by the RFB test
station's balance/power measurement system.

File format
-----------
Plain-text files with a ``[Raw Data]`` section containing tab-delimited rows:

    Number  Time  Temperature  Voltage  Weight  Power  [State]

Where ``Time`` is formatted as ``HH:MM:SS.ss``.

Public API
----------
    parse_rfb_file(path)        -> pd.DataFrame | None
    load_rfb_files(paths)       -> pd.DataFrame

Output DataFrame columns
------------------------
    time_s      float  — elapsed seconds normalised to start at 0
    Power_W     float  — measured RF power (W)
    temp_c      float  — temperature (°C), when present
    voltage_v   float  — voltage (V), when present
    weight_g    float  — weight (g), when present
    state       str    — state label string, when present
    time_raw    str    — original time string from the file
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd


# ---------------------------------------------------------------------------
# Per-file parser
# ---------------------------------------------------------------------------

def parse_rfb_file(path: Path) -> pd.DataFrame | None:
    """Parse one ``.RFB`` file and return a normalised power time-series.

    Returns ``None`` if the file lacks a ``[Raw Data]`` section or cannot be
    opened.  An empty DataFrame (with correct columns) is returned if the
    section exists but contains no parseable data rows.
    """
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None

    if "[Raw Data]" not in content:
        return None

    raw_section = content.split("[Raw Data]")[1].strip()
    lines = [ln.strip() for ln in raw_section.splitlines() if ln.strip()]

    rows: list[dict] = []
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 6:
            continue

        try:
            time_str = parts[1]
            power    = float(parts[5])
        except (ValueError, IndexError):
            continue

        row: dict = {"time_raw": time_str, "Power_W": power}

        time_s = _parse_time_to_seconds(time_str)
        if time_s is not None:
            row["time_s"] = time_s

        # Optional columns (Temperature, Voltage, Weight)
        try:
            row["temp_c"]    = float(parts[2])
            row["voltage_v"] = float(parts[3])
            row["weight_g"]  = float(parts[4])
        except (ValueError, IndexError):
            pass

        if len(parts) >= 7:
            row["state"] = parts[6].strip()

        rows.append(row)

    if not rows:
        return pd.DataFrame(columns=["time_raw", "Power_W", "time_s"])

    df = pd.DataFrame(rows)

    # Normalise time axis to start at 0
    if "time_s" in df.columns:
        df["time_s"] = df["time_s"] - df["time_s"].min()

    return df


# ---------------------------------------------------------------------------
# Multi-file loader
# ---------------------------------------------------------------------------

def load_rfb_files(paths: list[Path]) -> pd.DataFrame:
    """Parse multiple ``.RFB`` files and concatenate into a single DataFrame.

    Attaches ``unit_id``, ``run_label``, ``cycle`` from the filename when the
    consolidated staging naming convention is recognised.  Files that fail to
    parse are silently skipped.

    Returns an empty :class:`pd.DataFrame` if no files produce valid data.
    """
    from rfb_core.parsers.filename import (
        parse_consolidated_name,
        parse_legacy_rfb_name,
    )

    all_frames: list[pd.DataFrame] = []

    for path in paths:
        df = parse_rfb_file(path)
        if df is None or df.empty:
            continue

        meta = parse_consolidated_name(path)
        if meta:
            df["unit_id"]   = meta.unit_id
            df["run_label"] = meta.run_label
            df["cycle"]     = meta.cycle if meta.cycle is not None else 1
        else:
            result = parse_legacy_rfb_name(path)
            if result:
                unit, run_number = result
                df["unit_id"]   = unit
                df["run_label"] = f"rfb_run{run_number}"
                df["cycle"]     = 1
            else:
                df["unit_id"]   = path.stem
                df["run_label"] = "unknown"
                df["cycle"]     = 1

        all_frames.append(df)

    if not all_frames:
        return pd.DataFrame()

    return pd.concat(all_frames, ignore_index=True)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _parse_time_to_seconds(time_str: str) -> float | None:
    """Convert ``HH:MM:SS.ss`` or ``MM:SS.ss`` to total seconds.

    Returns ``None`` if the string cannot be parsed.
    """
    parts = time_str.strip().split(":")
    try:
        if len(parts) == 3:
            h, m, s = float(parts[0]), float(parts[1]), float(parts[2])
            return h * 3600.0 + m * 60.0 + s
        if len(parts) == 2:
            m, s = float(parts[0]), float(parts[1])
            return m * 60.0 + s
    except ValueError:
        pass
    return None
