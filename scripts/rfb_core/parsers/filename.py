#!/usr/bin/env python3
"""
rfb_core/parsers/filename.py

Single source of truth for all filename-based metadata parsing across the
RFB data pipeline.  Centralising these regexes here means that any change to
the staging naming convention only needs to happen in one place.

Naming conventions handled
--------------------------

Consolidated staging (from consolidate_test_runs.py)
    {unit_id}_{source}_run{N}[_cycle{M}][_{descriptor}].{ext}
    Examples:
        043108_debug_run1_cycle2.csv
        043108_original_run1.mat
        043108_retest_run2_cycle1_log.log
        043108_original_run1_cycle1_octiv_py.csv

    Special case — "original" runs have no run number suffix in the folder
    name, but the filename still carries run1:
        043108_original_run1_cycle1_octiv_py.csv

Legacy octiv filenames
    {unit}_{cycle}_octiv_py.csv  or  {unit}-{cycle}-octiv.csv
    Examples: 043110_1_octiv_py.csv, 039466A_2_octiv_py.csv

RFB raw filenames
    {unit}-{run}.RFB  (e.g. 043108-1.RFB)

Public API
----------
    parse_consolidated_name(path)    -> FileMeta | None
    parse_legacy_octiv_name(path)    -> (unit, cycle) | None
    parse_legacy_rfb_name(path)      -> (unit, run_number) | None
    parse_any_rfb_name(path)         -> FileMeta | None
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from rfb_core.models import FileMeta


# ---------------------------------------------------------------------------
# Compiled patterns
# ---------------------------------------------------------------------------

#: Canonical staging pattern: {unit}_{source}_run{N}[_cycle{M}][_{desc}].{ext}
CONSOLIDATED_NAME_RE = re.compile(
    r"^(?P<unit>.+?)_(?P<source>.+?)_run(?P<runnum>\d+)"
    r"(?:_cycle(?P<cycle>\d+))?"
    r"(?:_(?P<desc>[^.]+?))?\.(?P<ext>[^.]+)$",
    re.IGNORECASE,
)

#: Legacy octiv: 043110_1_octiv_py.csv  /  039466A_2_octiv_py.csv
LEGACY_OCTIV_RE = re.compile(
    r"^(?P<unit>.+?)[_-](?P<cycle>\d+).*octiv.*\.csv$",
    re.IGNORECASE,
)

#: RFB raw: 043108-1.RFB
LEGACY_RFB_RE = re.compile(
    r"^(?P<unit>.+?)-(?P<runnum>\d+)\.rfb$",
    re.IGNORECASE,
)

#: Fallback generic: first token is serial, optional second numeric is cycle
GENERIC_NAME_RE = re.compile(
    r"^(?P<unit>[^_-]+)(?:[-_](?P<cycle>\d+))?",
    re.IGNORECASE,
)

# Extension → internal file-type string
_EXT_FILE_TYPES: dict[str, str] = {
    "csv": "octiv_csv",
    "mat": "mat",
    "log": "log",
    "rfb": "rfb",
    "txt": "txt",
}


# ---------------------------------------------------------------------------
# Public parsers
# ---------------------------------------------------------------------------

def parse_consolidated_name(path: Path) -> Optional[FileMeta]:
    """Parse a consolidated staging filename into :class:`FileMeta`.

    Returns ``None`` if the filename does not match the consolidated pattern.
    """
    m = CONSOLIDATED_NAME_RE.match(path.name)
    if not m:
        return None

    unit       = m.group("unit")
    source     = m.group("source")
    run_number = int(m.group("runnum"))
    cycle      = int(m.group("cycle")) if m.group("cycle") else None
    desc       = m.group("desc") or ""
    ext        = (m.group("ext") or "").lower()

    # "original" runs keep just "original"; others get "source_runN"
    run_label  = source if source == "original" else f"{source}_run{run_number}"
    file_type  = _EXT_FILE_TYPES.get(ext, "unknown")

    return FileMeta(
        unit_id=unit,
        source=source,
        run_number=run_number,
        run_label=run_label,
        cycle=cycle,
        descriptor=desc,
        path=path,
        file_type=file_type,
    )


def parse_legacy_octiv_name(path: Path) -> Optional[tuple[str, int]]:
    """Parse a legacy octiv filename.

    Returns ``(unit_id, cycle)`` or ``None`` if the name does not match.
    """
    m = LEGACY_OCTIV_RE.match(path.name)
    if not m:
        return None
    return m.group("unit"), int(m.group("cycle"))


def parse_legacy_rfb_name(path: Path) -> Optional[tuple[str, int]]:
    """Parse a raw RFB filename like ``043108-1.RFB``.

    Returns ``(unit_id, run_number)`` or ``None``.
    """
    m = LEGACY_RFB_RE.match(path.name)
    if not m:
        return None
    return m.group("unit"), int(m.group("runnum"))


def parse_any_rfb_name(path: Path) -> Optional[FileMeta]:
    """Try consolidated naming first, then legacy patterns.

    Returns a :class:`FileMeta` with ``source='unknown'`` for legacy filenames,
    or ``None`` if no pattern matches.
    """
    meta = parse_consolidated_name(path)
    if meta:
        return meta

    result = parse_legacy_octiv_name(path)
    if result:
        unit, cycle = result
        return FileMeta(
            unit_id=unit,
            source="unknown",
            run_number=1,
            run_label="unknown_run1",
            cycle=cycle,
            path=path,
            file_type="octiv_csv",
        )

    result = parse_legacy_rfb_name(path)
    if result:
        unit, run_number = result
        return FileMeta(
            unit_id=unit,
            source="unknown",
            run_number=run_number,
            run_label=f"unknown_run{run_number}",
            path=path,
            file_type="rfb",
        )

    return None
