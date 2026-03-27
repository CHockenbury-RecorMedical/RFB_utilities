#!/usr/bin/env python3
"""
rfb_core/parsers/log_file.py

Reusable parser for generator ``.log`` files produced by the RFB test station.

Each ``.log`` file contains one or two pulse tables with space/tab-delimited
rows.  The table header begins with ``Gen_Time``; each data row contains (from
the right): ``Fpow  Rpow  DAC  PowSet  Time``.

Public API
----------
    parse_log_file(path)        -> pd.DataFrame
    load_log_files(paths)       -> pd.DataFrame

Output DataFrame columns
------------------------
    gen_time  str    — original HH:MM:SS timestamp string from the log
    pulse     int    — pulse index (1 or 2) within the file
    time_ms   float  — elapsed time in ms (last column in the log)
    time_s    float  — elapsed time in seconds
    fpow_w    float  — forward power (W)
    rpow_w    float  — reflected power (W)
    delta_w   float  — fpow_w - rpow_w (net absorbed power)
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd


# ---------------------------------------------------------------------------
# Per-file parser
# ---------------------------------------------------------------------------

def parse_log_file(path: Path) -> pd.DataFrame:
    """Parse one generator ``.log`` file into a normalised :class:`pd.DataFrame`.

    Parsing strategy
    ----------------
    - Detect pulse boundaries at header lines beginning with ``Gen_Time``.
    - Skip the units/header line beginning with ``hh:mm:ss``.
    - Read fixed right-anchored fields: ``[..., Fpow(-5), Rpow(-4), ..., Time(-1)]``.
    - Returns a DataFrame with the correct columns but zero rows if the file
      cannot be read or contains no valid data rows.
    """
    _EMPTY = pd.DataFrame(
        columns=["gen_time", "pulse", "time_ms", "time_s", "fpow_w", "rpow_w", "delta_w"]
    )

    rows: list[dict] = []
    pulse_index = 0

    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            for raw in fh:
                line = raw.strip()
                if not line:
                    continue

                # Pulse boundary: table header repeats for each pulse
                if line.startswith("Gen_Time"):
                    pulse_index += 1
                    continue

                # Units / secondary header line
                if line.lower().startswith("hh:mm:ss"):
                    continue

                parts = line.split()
                if len(parts) < 6:
                    continue

                gen_time = parts[0]
                try:
                    time_ms = float(parts[-1])
                    fpow    = float(parts[-5])
                    rpow    = float(parts[-4])
                except (ValueError, IndexError):
                    continue

                rows.append(
                    {
                        "gen_time": gen_time,
                        "pulse":    pulse_index if pulse_index > 0 else 1,
                        "time_ms":  time_ms,
                        "time_s":   time_ms / 1000.0,
                        "fpow_w":   fpow,
                        "rpow_w":   rpow,
                        "delta_w":  fpow - rpow,
                    }
                )

    except OSError:
        return _EMPTY

    if not rows:
        return _EMPTY

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Multi-file loader
# ---------------------------------------------------------------------------

def load_log_files(paths: list[Path]) -> pd.DataFrame:
    """Parse multiple ``.log`` files and concatenate into a single DataFrame.

    Attaches ``unit_id``, ``run_label``, ``cycle`` columns from the filename
    when the consolidated staging naming convention is recognised.  Files that
    produce no valid rows are silently skipped.

    Returns an empty :class:`pd.DataFrame` if no files produce valid data.
    """
    from rfb_core.parsers.filename import parse_consolidated_name

    all_frames: list[pd.DataFrame] = []

    for path in paths:
        df = parse_log_file(path)
        if df.empty:
            continue

        meta = parse_consolidated_name(path)
        if meta:
            df["unit_id"]   = meta.unit_id
            df["run_label"] = meta.run_label
            df["cycle"]     = meta.cycle if meta.cycle is not None else 1
        else:
            df["unit_id"]   = path.stem
            df["run_label"] = "unknown"
            df["cycle"]     = 1

        all_frames.append(df)

    if not all_frames:
        return pd.DataFrame()

    return pd.concat(all_frames, ignore_index=True)
