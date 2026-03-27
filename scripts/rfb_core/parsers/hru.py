#!/usr/bin/env python3
"""
rfb_core/parsers/hru.py

Filename parser for HRU (High-Resolution Uniformity) transducer artifacts.

HRU artifact filenames follow the pattern::

    xdcr_D{lot}_{sn6}_{DDMonYYYYHHMMSS}[_{extra}].(pdf|mat)

Examples::

    xdcr_DM12345_043108_05Jun2024113639.mat
    xdcr_DM12345_043108_05Jun2024113639.pdf
    xdcr_DM12345_043108_05Jun2024113639_retry.mat

This module mirrors the parsing logic from ``collect_hru_files.py`` so that
``rfb_core`` is self-contained and importable without depending on the
``data_processing`` scripts being on ``sys.path``.

Public API
----------
    ParsedHRU                   : dataclass — extracted fields from one filename
    parse_hru_filename(path)    -> ParsedHRU
    looks_like_hru(name)        -> bool
    normalize_lot(value)        -> str | None
    normalize_sn6(value)        -> str | None
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Compiled patterns
# ---------------------------------------------------------------------------

_DT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # DDMonYYYYHHMMSS  e.g. 05Jun2024113639
    (re.compile(r"(?<!\d)(\d{2}[A-Za-z]{3}\d{4}\d{6})(?!\d)"), "%d%b%Y%H%M%S"),
    # YYYYMMDDHHMMSS   e.g. 20240605113639
    (re.compile(r"(?<!\d)(\d{14})(?!\d)"),                       "%Y%m%d%H%M%S"),
]

_LOT_PATTERNS: list[re.Pattern[str]] = [
    # D-prefixed lot: DM12345 or DP12345
    re.compile(r"(?<![A-Za-z0-9])D([MP]\d{4,7})(?![A-Za-z0-9])", re.IGNORECASE),
    # Bare lot: M12345 or P12345
    re.compile(r"(?<![A-Za-z0-9])([MP]\d{4,7})(?![A-Za-z0-9])",  re.IGNORECASE),
]

_SN6_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")

#: File extensions recognised as HRU artifacts.
ALLOWED_EXTS: frozenset[str] = frozenset({".mat", ".pdf", ".csv"})


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class ParsedHRU:
    """Fields extracted from one HRU artifact filename.

    Attributes
    ----------
    lot             Lot identifier (e.g. ``"M12345"``), or ``None``.
    sn6             6-digit serial number string, or ``None``.
    timestamp_token Raw datetime token from the filename, or ``None``.
    timestamp_iso   ISO-formatted datetime string, or ``None``.
    extension       Lower-case file extension (e.g. ``".mat"``).
    status          ``"parsed"`` if required fields were found, else ``"unparsed"``.
    error           Human-readable error description when ``status == "unparsed"``.
    """
    lot:             Optional[str]
    sn6:             Optional[str]
    timestamp_token: Optional[str]
    timestamp_iso:   Optional[str]
    extension:       str
    status:          str   # "parsed" | "unparsed"
    error:           str


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def looks_like_hru(name: str) -> bool:
    """Return ``True`` if *name* looks like an HRU artifact filename."""
    low = name.lower()
    return "xdcr" in low and any(low.endswith(e) for e in ALLOWED_EXTS)


def normalize_lot(value: Any) -> Optional[str]:
    """Extract and normalise a lot identifier.

    Strips the optional ``D`` prefix, uppercases, and returns e.g. ``"M12345"``.
    Returns ``None`` if no recognisable lot identifier is found.
    """
    if value is None:
        return None
    text = str(value).strip().upper()
    if not text:
        return None
    for pattern in _LOT_PATTERNS:
        m = pattern.search(text)
        if m:
            # group(1) is the lot without the D prefix
            grp = m.group(1) if m.lastindex and m.lastindex >= 1 else m.group(0)
            return grp.upper()
    return None


def normalize_sn6(value: Any) -> Optional[str]:
    """Extract and normalise a serial number to a 6-digit zero-padded string.

    Tries 6-digit, 5-digit, then 4-digit patterns in that order.
    Returns ``None`` if no numeric substring is found.
    """
    if value is None:
        return None
    text = str(value).strip()
    for digits in (6, 5, 4):
        m = re.search(rf"(?<!\d)(\d{{{digits}}})(?!\d)", text)
        if m:
            return m.group(1).zfill(6)
    return None


def parse_hru_filename(path: Path) -> ParsedHRU:
    """Parse lot, SN6, and timestamp from an HRU artifact ``Path``.

    Returns a :class:`ParsedHRU` with ``status="parsed"`` when at least the
    ``sn6`` and a valid timestamp are found.
    """
    name = path.name
    ext  = path.suffix.lower()

    if ext not in ALLOWED_EXTS:
        return ParsedHRU(None, None, None, None, ext, "unparsed", "unsupported extension")

    # ── Lot ──────────────────────────────────────────────────────────────────
    lot: Optional[str] = None
    for lp in _LOT_PATTERNS:
        m = lp.search(name)
        if m:
            raw = m.group(0)
            lot = normalize_lot(raw)
            if lot:
                break

    # ── SN6 ──────────────────────────────────────────────────────────────────
    sn_m = _SN6_RE.search(name)
    sn6: Optional[str] = sn_m.group(1) if sn_m else None

    # ── Timestamp ────────────────────────────────────────────────────────────
    ts_token: Optional[str] = None
    ts_iso:   Optional[str] = None
    ts_err:   Optional[str] = None

    for pat, dtfmt in _DT_PATTERNS:
        m = pat.search(name)
        if not m:
            continue
        ts_token = m.group(1)
        try:
            if dtfmt == "%d%b%Y%H%M%S":
                # Normalise month to title-case before strptime
                token_norm = ts_token[:2] + ts_token[2:5].title() + ts_token[5:]
                dt = datetime.strptime(token_norm, dtfmt)
            else:
                dt = datetime.strptime(ts_token, dtfmt)
            ts_iso = dt.isoformat(sep=" ")
        except Exception as exc:
            ts_err = repr(exc)
        break

    # ── Status ───────────────────────────────────────────────────────────────
    if sn6 and ts_token and not ts_err:
        return ParsedHRU(lot, sn6, ts_token, ts_iso, ext, "parsed", "")

    missing: list[str] = []
    if not sn6:
        missing.append("sn6")
    if not ts_token:
        missing.append("timestamp")
    elif ts_err:
        missing.append(f"timestamp_parse:{ts_err}")

    return ParsedHRU(
        lot, sn6, ts_token, ts_iso, ext,
        "unparsed", "missing " + ",".join(missing),
    )
