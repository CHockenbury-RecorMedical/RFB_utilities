#!/usr/bin/env python3
"""
collect_impedance_scans.py

Modular library + standalone script for collecting transducer impedance scan
CSV files from O:\\Transducers\\Impedance Scans\\.

Filename conventions handled
-----------------------------
  {SN}.csv           – original scan
  {SN}r.csv          – retest (single letter suffix)
  {SN}R-1.csv        – retest with count
  {SN}-1.csv         – numbered retest
  {SN}Y.csv          – alternate-cable retest
  {SN}with chip.csv  – descriptive-text suffix

Where SN is a 4–7 digit serial number.  All SNs are normalized to a
zero-padded 6-digit string internally so '43108' and '043108' resolve to the
same group of files.

Public API (importable)
-----------------------
    parse_impedance_filename(path)           -> ImpedanceScanFile | None
    iter_impedance_files(src, recursive)     -> Iterator[ImpedanceScanFile]
    scan_all_impedance_files(src, ...)       -> dict[sn, list[ImpedanceScanFile]]
    find_scans_for_sn(sn, src, ...)          -> list[ImpedanceScanFile]
    find_scans_for_sns(sns, src, ...)        -> dict[sn, list[ImpedanceScanFile]]
    read_impedance_csv(path)                 -> pd.DataFrame | None
    stage_impedance_scans(sns, src, dst, ...)-> list[dict]  (manifest rows)

Standalone usage
----------------
    python collect_impedance_scans.py

    Edit the constants in the CONFIG section below.  Set DRY_RUN = True for
    a safe first pass — it will print every action without touching any files.
"""

from __future__ import annotations

import csv
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

import pandas as pd


# ============================================================
# CONFIG  (constant-driven — no CLI parser)
# ============================================================

SRC_ROOT = Path(r"O:\Transducers\Impedance Scans")
DST_ROOT = Path(r"O:\Operations\Christian\localWork\impedance_scans_staging")

# Serial numbers to collect.  Leave empty to collect ALL files found.
# Example: INCLUDE_SNS = ["043108", "041661"]
INCLUDE_SNS: list[str] = []

# If True, print planned actions but do not copy files or create directories.
DRY_RUN = True

# Whether to recurse into subdirectories of SRC_ROOT.
# The main scan folder is flat; set True only if you need Bode Validation, etc.
RECURSIVE = False

# Destination directory layout:
#   "flat"  – all files written directly into DST_ROOT
#   "by_sn" – one sub-folder per SN (e.g. DST_ROOT/043108/043108.csv)
COPY_MODE = "by_sn"


# ============================================================
# INTERNALS
# ============================================================

# Captures a leading 4–7 digit run as the SN and anything after as the suffix.
# Examples:
#   "043108r"   -> ("043108", "r")
#   "0010465"   -> ("0010465", "")
#   "014930R-1" -> ("014930", "R-1")
#   "043108with chip" -> ("043108", "with chip")
_SN_RE = re.compile(r"^(\d{4,7})(.*)?$", re.IGNORECASE)

# Canonical column name mapping for the Bode100 impedance CSV format.
IMPEDANCE_COLUMNS: dict[str, str] = {
    "Frequency (Hz)":         "freq_hz",
    "Impedance-Real(Ohm)":    "real_ohm",
    "Impedance-Imag(Ohm)":    "imag_ohm",
    "Impedance-absolut(Ohm)": "abs_ohm",
}


def normalize_sn(value: str | int) -> str:
    """Extract digits and zero-pad to at least 6 characters.

    Returns an empty string if no digits are present.

    Examples
    --------
    >>> normalize_sn("43108")
    '043108'
    >>> normalize_sn("043108")
    '043108'
    >>> normalize_sn("0010465")   # 7-digit SN preserved as-is
    '0010465'
    """
    digits = re.sub(r"\D", "", str(value))
    if not digits:
        return ""
    return digits.zfill(6)


# ============================================================
# DATA CLASS
# ============================================================

@dataclass
class ImpedanceScanFile:
    """Parsed metadata for a single impedance scan file.

    Attributes
    ----------
    path      : full Path to the source CSV file
    sn        : normalized serial number (zero-padded to ≥6 digits)
    suffix    : characters that follow the SN digits in the stem
                (empty string for original scans, e.g. "r", "R-1", "-2")
    is_retest : True when *suffix* is non-empty
    mtime     : file modification time (epoch seconds, 0.0 if unavailable)
    """
    path:      Path
    sn:        str
    suffix:    str
    is_retest: bool
    mtime:     float = 0.0

    @property
    def scan_label(self) -> str:
        """Stem-style label combining SN and suffix (e.g. '043108r')."""
        return f"{self.sn}{self.suffix}" if self.suffix else self.sn

    @property
    def mtime_iso(self) -> str:
        """ISO-formatted modification timestamp string."""
        return datetime.fromtimestamp(self.mtime).isoformat() if self.mtime else ""


# ============================================================
# PUBLIC API
# ============================================================

def parse_impedance_filename(path: Path) -> ImpedanceScanFile | None:
    """Parse *path* and return an :class:`ImpedanceScanFile`, or None.

    Returns None if the file is not a ``.csv`` or if the stem does not
    start with a 4–7 digit serial number.

    The caller may pass any Path object; the stat call for *mtime* is made
    lazily so callers that already have an ``os.DirEntry`` stat result can
    assign ``result.mtime`` themselves to avoid a redundant syscall.

    Parameters
    ----------
    path : Path
        Path to the candidate file (does not need to exist yet).

    Examples
    --------
    >>> f = parse_impedance_filename(Path("043108r.csv"))
    >>> f.sn, f.suffix, f.is_retest
    ('043108', 'r', True)
    """
    if path.suffix.lower() != ".csv":
        return None
    m = _SN_RE.match(path.stem)
    if not m:
        return None
    raw_sn, suffix = m.group(1), (m.group(2) or "").strip()
    sn = normalize_sn(raw_sn)
    if not sn:
        return None
    is_retest = bool(suffix)
    # mtime is intentionally left at 0.0 here — iter_impedance_files assigns
    # it from the cached DirEntry.stat() to avoid a redundant network stat call.
    # Direct callers of parse_impedance_filename can set result.mtime themselves.
    return ImpedanceScanFile(path=path, sn=sn, suffix=suffix,
                             is_retest=is_retest, mtime=0.0)


def iter_impedance_files(
    src_root: Path = SRC_ROOT,
    recursive: bool = False,
) -> Iterator[ImpedanceScanFile]:
    """Yield one :class:`ImpedanceScanFile` per valid impedance scan CSV.

    Uses ``os.scandir`` so the ``DirEntry`` stat cache is reused — avoids
    a separate round-trip per file on network shares.  Permission-denied
    directories are silently skipped.

    Parameters
    ----------
    src_root  : root directory to search
    recursive : if True, descend into sub-directories
    """
    if not recursive:
        try:
            with os.scandir(src_root) as it:
                for entry in it:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    p = Path(entry.path)
                    if p.suffix.lower() != ".csv":
                        continue
                    result = parse_impedance_filename(p)
                    if result is None:
                        continue
                    # Reuse cached DirEntry stat — no extra network call
                    try:
                        result.mtime = entry.stat().st_mtime
                    except OSError:
                        pass
                    yield result
        except OSError:
            return
    else:
        stack: list[str] = [str(src_root)]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                p = Path(entry.path)
                                if p.suffix.lower() != ".csv":
                                    continue
                                result = parse_impedance_filename(p)
                                if result is None:
                                    continue
                                try:
                                    result.mtime = entry.stat().st_mtime
                                except OSError:
                                    pass
                                yield result
                        except OSError:
                            continue
            except OSError:
                continue


def scan_all_impedance_files(
    src_root: Path = SRC_ROOT,
    recursive: bool = False,
) -> dict[str, list[ImpedanceScanFile]]:
    """Build a full index of every impedance scan file under *src_root*.

    Returns
    -------
    dict[sn, list[ImpedanceScanFile]]
        Keys are normalized SNs.  Each list is sorted so that the original
        scan (empty suffix) comes first, followed by retests ordered by
        modification time (oldest → newest).

    Examples
    --------
    >>> index = scan_all_impedance_files(SRC_ROOT)
    >>> len(index)           # number of unique SNs found
    12450
    >>> index["043108"]      # original + retest for SN 043108
    [ImpedanceScanFile(sn='043108', suffix='', ...), ImpedanceScanFile(sn='043108', suffix='r', ...)]
    """
    index: dict[str, list[ImpedanceScanFile]] = {}
    for isf in iter_impedance_files(src_root, recursive=recursive):
        index.setdefault(isf.sn, []).append(isf)
    # Sort: original first, then retests by mtime ascending
    for sn in index:
        index[sn].sort(key=lambda x: (bool(x.suffix), x.mtime))
    return index


def find_scans_for_sn(
    sn: str | int,
    src_root: Path = SRC_ROOT,
    recursive: bool = False,
) -> list[ImpedanceScanFile]:
    """Return all impedance scan files whose SN matches *sn*.

    Both *sn* and each file's SN are normalized before comparison, so
    ``'43108'`` and ``'043108'`` resolve to the same results.  Retests
    (e.g. ``'043108r'``, ``'043108R-1'``) are always included.

    The result list is sorted: original scan first, then retests by mtime.

    Parameters
    ----------
    sn       : serial number to search for (string or int)
    src_root : directory to scan
    recursive: whether to descend into sub-directories
    """
    target = normalize_sn(sn)
    if not target:
        return []
    matches = [
        isf for isf in iter_impedance_files(src_root, recursive=recursive)
        if isf.sn == target
    ]
    matches.sort(key=lambda x: (bool(x.suffix), x.mtime))
    return matches


def find_scans_for_sns(
    sns: list[str] | set[str],
    src_root: Path = SRC_ROOT,
    recursive: bool = False,
) -> dict[str, list[ImpedanceScanFile]]:
    """Return impedance scan files for a collection of serial numbers.

    Makes a single pass over the source directory regardless of how many
    SNs are requested, so this is efficient even for large input lists.

    Parameters
    ----------
    sns      : iterable of serial numbers (strings or ints)
    src_root : directory to scan
    recursive: whether to descend into sub-directories

    Returns
    -------
    dict[normalized_sn, list[ImpedanceScanFile]]
        Every requested SN appears as a key; its value is an empty list if
        no files were found.  Files are sorted: original first, retests by mtime.
    """
    targets = {normalize_sn(s) for s in sns if normalize_sn(s)}
    result: dict[str, list[ImpedanceScanFile]] = {t: [] for t in targets}
    for isf in iter_impedance_files(src_root, recursive=recursive):
        if isf.sn in targets:
            result[isf.sn].append(isf)
    for sn in result:
        result[sn].sort(key=lambda x: (bool(x.suffix), x.mtime))
    return result


def read_impedance_csv(path: Path) -> pd.DataFrame | None:
    """Read a single impedance scan CSV and return a tidy DataFrame.

    Column names are standardized:

    ==============================  ============
    Original name                   Standardized
    ==============================  ============
    ``Frequency (Hz)``              ``freq_hz``
    ``Impedance-Real(Ohm)``         ``real_ohm``
    ``Impedance-Imag(Ohm)``         ``imag_ohm``
    ``Impedance-absolut(Ohm)``      ``abs_ohm``
    ==============================  ============

    Any columns not in the mapping are passed through unchanged.

    Returns None and prints a warning on read errors.
    """
    try:
        df = pd.read_csv(path, encoding="utf-8-sig")
        rename_map = {k: v for k, v in IMPEDANCE_COLUMNS.items() if k in df.columns}
        return df.rename(columns=rename_map)
    except Exception as e:
        print(f"  Warning: could not read {path.name}: {e}")
        return None


def stage_impedance_scans(
    sns: list[str] | set[str],
    src_root: Path = SRC_ROOT,
    dst_root: Path = DST_ROOT,
    dry_run: bool = True,
    copy_mode: str = "by_sn",
    recursive: bool = False,
) -> list[dict]:
    """Copy impedance scan files into *dst_root* and return manifest rows.

    Parameters
    ----------
    sns       : serial numbers to collect.  Pass an empty list/set to collect
                every file found under *src_root*.
    src_root  : source directory
    dst_root  : destination root
    dry_run   : if True, log actions but do not copy or create directories
    copy_mode : ``"flat"``  — all files written directly into *dst_root*
                ``"by_sn"`` — one sub-folder per SN (default)
    recursive : whether to descend into sub-directories of *src_root*

    Returns
    -------
    list of dicts
        One row per file; suitable for writing to a manifest CSV via
        ``csv.DictWriter``.  Fields: ``sn``, ``suffix``, ``is_retest``,
        ``original_path``, ``dest_path``, ``mtime``, ``status``, ``error``.
    """
    if not dry_run:
        dst_root.mkdir(parents=True, exist_ok=True)

    # None means "all SNs"; empty set means the caller passed an empty list
    target_set: set[str] | None = (
        {normalize_sn(s) for s in sns if normalize_sn(s)} if sns else None
    )

    manifest: list[dict] = []

    for isf in iter_impedance_files(src_root, recursive=recursive):
        if target_set is not None and isf.sn not in target_set:
            continue

        dest_dir  = (dst_root / isf.sn) if copy_mode == "by_sn" else dst_root
        dest_file = dest_dir / isf.path.name

        row: dict = {
            "sn":            isf.sn,
            "suffix":        isf.suffix,
            "is_retest":     isf.is_retest,
            "original_path": str(isf.path),
            "dest_path":     str(dest_file),
            "mtime":         isf.mtime_iso,
            "status":        "",
            "error":         "",
        }

        if dry_run:
            row["status"] = "dry_run"
            try:
                rel = dest_file.relative_to(dst_root)
            except ValueError:
                rel = dest_file
            print(f"  [DRY RUN] {isf.path.name:<40s}  ->  {rel}")
        else:
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(isf.path, dest_file)
                row["status"] = "copied"
            except Exception as e:
                row["status"] = "error"
                row["error"]  = str(e)
                print(f"  ERROR copying {isf.path.name}: {e}")

        manifest.append(row)

    return manifest


# ============================================================
# STANDALONE ENTRY POINT
# ============================================================

def main() -> None:
    print("=" * 70)
    print("Impedance Scan Collector")
    print(f"  Source    : {SRC_ROOT}")
    print(f"  Dest      : {DST_ROOT}")
    print(f"  Filter    : {INCLUDE_SNS if INCLUDE_SNS else '(all SNs)'}")
    print(f"  copy_mode : {COPY_MODE}")
    print(f"  dry_run   : {DRY_RUN}")
    print(f"  recursive : {RECURSIVE}")
    print("=" * 70)

    if not SRC_ROOT.exists():
        raise SystemExit(f"Source path does not exist: {SRC_ROOT}")

    if not INCLUDE_SNS:
        # Scan everything — print a summary first so the user can see scope
        print("Building full file index (no SN filter)...")
        index = scan_all_impedance_files(SRC_ROOT, recursive=RECURSIVE)
        total_files   = sum(len(v) for v in index.values())
        total_retests = sum(sum(1 for f in v if f.is_retest) for v in index.values())
        print(f"  {total_files} scan files across {len(index)} unique SNs "
              f"({total_retests} retest files).\n")
    else:
        print(f"Searching for {len(INCLUDE_SNS)} specified SN(s)...\n")

    manifest = stage_impedance_scans(
        sns=INCLUDE_SNS,
        src_root=SRC_ROOT,
        dst_root=DST_ROOT,
        dry_run=DRY_RUN,
        copy_mode=COPY_MODE,
        recursive=RECURSIVE,
    )

    # Write manifest CSV (only when not a dry run)
    manifest_path = DST_ROOT / "impedance_manifest.csv"
    if not DRY_RUN:
        fieldnames = ["sn", "suffix", "is_retest", "original_path",
                      "dest_path", "mtime", "status", "error"]
        try:
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            with open(manifest_path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(manifest)
            print(f"Manifest written: {manifest_path.resolve()}")
        except Exception as e:
            print(f"Warning: could not write manifest: {e}")
    else:
        print(f"\n[DRY RUN] Would process {len(manifest)} files.")
        print(f"[DRY RUN] Manifest would be written to: {manifest_path}")

    copied = sum(1 for r in manifest if r["status"] == "copied")
    errors = sum(1 for r in manifest if r["status"] == "error")
    print("=" * 70)
    print(f"Done.  copied={copied}  errors={errors}  dry_run={DRY_RUN}")
    print("=" * 70)


if __name__ == "__main__":
    main()
