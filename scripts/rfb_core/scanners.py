#!/usr/bin/env python3
"""
rfb_core/scanners.py

Fast, reusable file-discovery functions for the RFB data pipeline.

All functions are side-effect-free (no copies, no writes) and return lists or
iterators, making them easy to compose, cache, and test.  They are tuned for
Windows network shares by minimising redundant stat() round-trips via the
os.scandir DirEntry cache.

Public API
----------
    iter_files_fast(base)               -> Iterator[(Path, os.stat_result)]
    find_rfb_data_files(base, ...)      -> list[ScanFile]
    find_impedance_files(src_root, ...) -> list[ScanFile]
    find_hru_files(src_root)            -> list[ScanFile]
    scan_staging_tree(staging_dir)      -> dict[unit_id, UnitRecord]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Iterator

from rfb_core.models import FileMeta, ScanFile, TestRun, UnitRecord

# ---------------------------------------------------------------------------
# Extension → file-type mapping
# ---------------------------------------------------------------------------

#: Extensions handled by the RFB data pipeline.
RFB_DATA_EXTS: frozenset[str] = frozenset({".csv", ".mat", ".log", ".rfb", ".txt"})

#: Extensions used for HRU transducer artifacts.
HRU_EXTS: frozenset[str] = frozenset({".mat", ".pdf", ".csv"})

_EXT_TO_FILE_TYPE: dict[str, str] = {
    ".csv": "octiv_csv",   # refined to 'impedance' when inside impedance_scans/
    ".mat": "mat",
    ".log": "log",
    ".rfb": "rfb",
    ".txt": "txt",
}


# ---------------------------------------------------------------------------
# Core traversal
# ---------------------------------------------------------------------------

def iter_files_fast(base: Path) -> Iterator[tuple[Path, os.stat_result]]:
    """Yield ``(Path, stat_result)`` for every file under *base* (recursive).

    Uses ``os.scandir`` so the ``DirEntry`` stat cache is reused — avoids a
    separate network round-trip per file compared to ``os.walk`` +
    ``os.path.getmtime``.  Directories that raise ``PermissionError`` or any
    other ``OSError`` are silently skipped.
    """
    stack = [str(base)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            yield Path(entry.path), entry.stat()
                    except OSError:
                        pass
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Typed file-discovery helpers
# ---------------------------------------------------------------------------

def find_rfb_data_files(
    base: Path,
    *,
    extensions: frozenset[str] = RFB_DATA_EXTS,
    exclude_dirs: frozenset[str] = frozenset({"__pycache__", ".git", "node_modules"}),
    limit_units: frozenset[str] | None = None,
) -> list[ScanFile]:
    """Return :class:`ScanFile` objects for every RFB data file under *base*.

    Parameters
    ----------
    base          : Root directory to scan (recursive).
    extensions    : File extensions to include (lower-case, with dot).
    exclude_dirs  : Directory names anywhere in the path to skip.
    limit_units   : If non-empty, only return files whose parsed ``unit_id``
                    appears in this set.  Files whose name cannot be parsed are
                    *always* included (conservative).

    Returns
    -------
    Unsorted list of :class:`ScanFile` objects.
    """
    # Lazy import to avoid circular dependency at module load time.
    from rfb_core.parsers.filename import parse_consolidated_name

    results: list[ScanFile] = []

    for path, stat in iter_files_fast(base):
        # Skip excluded directories
        if exclude_dirs and exclude_dirs.intersection(path.parts):
            continue

        ext = path.suffix.lower()
        if ext not in extensions:
            continue

        file_type = _EXT_TO_FILE_TYPE.get(ext, "unknown")
        meta = parse_consolidated_name(path)

        if meta:
            if limit_units and meta.unit_id not in limit_units:
                continue
            file_type = meta.file_type or file_type

        results.append(
            ScanFile(
                path=path,
                file_type=file_type,
                meta=meta,
                mtime=stat.st_mtime,
                ctime=stat.st_ctime,
            )
        )

    return results


def find_impedance_files(
    src_root: Path,
    recursive: bool = False,
) -> list[ScanFile]:
    """Return :class:`ScanFile` objects for impedance scan CSVs.

    Delegates to ``collect_impedance_scans.iter_impedance_files`` when that
    module is importable (richer metadata), otherwise falls back to a plain
    extension scan with no metadata.

    Parameters
    ----------
    src_root  : Root directory of the impedance scan file store.
    recursive : Whether to recurse into sub-directories.
    """
    _ensure_data_processing_on_path()

    try:
        from collect_impedance_scans import iter_impedance_files  # noqa: PLC0415

        results: list[ScanFile] = []
        for isf in iter_impedance_files(src_root, recursive=recursive):
            stat_mtime = 0.0
            try:
                stat_mtime = isf.path.stat().st_mtime
            except OSError:
                pass

            results.append(
                ScanFile(
                    path=isf.path,
                    file_type="impedance",
                    meta=FileMeta(
                        unit_id=isf.sn,
                        source="impedance",
                        run_number=0,
                        run_label="impedance_retest" if isf.is_retest else "impedance",
                        path=isf.path,
                        file_type="impedance",
                    ),
                    mtime=stat_mtime,
                )
            )
        return results

    except ImportError:
        pass

    # Fallback: plain extension scan
    results = []
    traversal = iter_files_fast(src_root) if recursive else _scandir_flat(src_root)
    for path, stat in traversal:
        if path.suffix.lower() == ".csv":
            results.append(
                ScanFile(path=path, file_type="impedance", mtime=stat.st_mtime)
            )
    return results


def find_hru_files(src_root: Path) -> list[ScanFile]:
    """Return :class:`ScanFile` objects for HRU artifact files (``xdcr_*``).

    Matches both ``.mat`` and ``.pdf`` files whose name contains ``xdcr``.
    Filename metadata is parsed lazily; callers that need ``lot`` / ``sn6``
    should call :func:`rfb_core.parsers.hru.parse_hru_filename` on
    ``scan_file.path``.
    """
    results: list[ScanFile] = []
    for path, stat in iter_files_fast(src_root):
        ext = path.suffix.lower()
        if ext not in HRU_EXTS:
            continue
        name_lower = path.name.lower()
        if not ("xdcr" in name_lower):
            continue
        file_type = (
            "hru_mat" if ext == ".mat"
            else "hru_pdf" if ext == ".pdf"
            else "hru_csv"
        )
        results.append(
            ScanFile(path=path, file_type=file_type, mtime=stat.st_mtime, ctime=stat.st_ctime)
        )
    return results


# ---------------------------------------------------------------------------
# Staging tree aggregation
# ---------------------------------------------------------------------------

def scan_staging_tree(staging_dir: Path) -> dict[str, UnitRecord]:
    """Enumerate a staging tree and return ``{unit_id: UnitRecord}``.

    Understands the layout produced by ``consolidate_test_runs.py``::

        staging/{unit_id}/original/             <- RFB octiv / log files
        staging/{unit_id}/{source}_run{N}/       <- RFB debug / retest files
        staging/{unit_id}/impedance_scans/       <- impedance scan CSVs

    Files that do not match the consolidated naming convention are skipped.
    ``manifest.csv`` and ``impedance_manifest.csv`` are always skipped.

    Returns
    -------
    Dict mapping ``unit_id`` string to a fully populated :class:`UnitRecord`.
    """
    from rfb_core.parsers.filename import parse_consolidated_name

    if not staging_dir.exists():
        return {}

    records:  dict[str, UnitRecord]             = {}
    run_map:  dict[tuple[str, str], TestRun]    = {}  # (unit_id, run_label) → TestRun

    _SKIP_NAMES = {"manifest.csv", "impedance_manifest.csv"}

    for path, stat in iter_files_fast(staging_dir):
        if path.name in _SKIP_NAMES:
            continue

        ext = path.suffix.lower()

        # ── Impedance scan files live in …/impedance_scans/ ──────────────────
        if "impedance_scans" in path.parts:
            if ext != ".csv":
                continue
            try:
                # Parent of impedance_scans/ is the unit folder.
                unit_id = path.parent.parent.name
            except Exception:
                continue
            rec = records.setdefault(unit_id, UnitRecord(unit_id=unit_id))
            rec.impedance_files.append(
                ScanFile(path=path, file_type="impedance", mtime=stat.st_mtime)
            )
            continue

        # ── Regular RFB data files ────────────────────────────────────────────
        if ext not in RFB_DATA_EXTS:
            continue

        meta = parse_consolidated_name(path)
        if meta is None:
            continue

        unit_id   = meta.unit_id
        run_label = meta.run_label
        file_type = _EXT_TO_FILE_TYPE.get(ext, "unknown")

        rec = records.setdefault(unit_id, UnitRecord(unit_id=unit_id))

        key = (unit_id, run_label)
        if key not in run_map:
            run = TestRun(
                unit_id=unit_id,
                run_label=run_label,
                source=meta.source,
                run_number=meta.run_number,
            )
            run_map[key] = run
            rec.runs.append(run)

        sf = ScanFile(
            path=path,
            file_type=file_type,
            meta=meta,
            mtime=stat.st_mtime,
            ctime=stat.st_ctime,
        )
        run_map[key].files.append(sf)

    return records


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _scandir_flat(directory: Path) -> Iterator[tuple[Path, os.stat_result]]:
    """Yield ``(Path, stat)`` for *direct children* of *directory* only."""
    try:
        with os.scandir(str(directory)) as it:
            for entry in it:
                try:
                    if entry.is_file(follow_symlinks=False):
                        yield Path(entry.path), entry.stat()
                except OSError:
                    pass
    except OSError:
        pass


def _ensure_data_processing_on_path() -> None:
    """Add scripts/data_processing to sys.path if not already present."""
    dp = Path(__file__).resolve().parents[1] / "data_processing"
    if str(dp) not in sys.path:
        sys.path.insert(0, str(dp))
