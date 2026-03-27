#!/usr/bin/env python3
"""
consolidate_test_runs.py

Recursively scans all subdirectories under a base path, discovers all files
produced by the RFB test system (octiv CSVs are simply one output type among
logs, raw dumps, summary tables, etc.) and groups them first by unit and then by
the containing folder.  Each distinct directory holding files for a serial
number is considered a single **RFB run**; run ordering is inferred by sorting
those folders by the earliest modification time of any file within.  This
reflects how the RFB system (original testing, debug iterations, etc.) created
separate folders for each attempt, even if the contents were not systematically
nested.

Produces a staging folder with all files renamed to embed run metadata:
  {unit}_{test_source}_run{n}_cycle{m}_octiv_py.csv

Also collects impedance scan CSVs from IMPEDANCE_SRC_ROOT for every unit in
the config and stages them under:
  staging/{unit}/impedance_scans/{unit}_impedance.csv        <- original
  staging/{unit}/impedance_scans/{unit}_impedance_{sfx}.csv  <- retests

Usage:
  python consolidate_test_runs.py
  (edit BASE_PATH, STAGING_DIR, IMPEDANCE_SRC_ROOT, COLLECT_IMPEDANCE_SCANS)

Output:
    All renamed RFB output files in STAGING_DIR (octiv CSVs, logs, etc.), ready
    for rfb_plotter_poly.py.  An impedance_manifest.csv is also written.
"""

import re
import os
import sys
import functools
import concurrent.futures
from pathlib import Path
from collections import defaultdict
import shutil
import csv
from datetime import datetime
import hashlib
import json

# ---------------------------------------------------------------------------
# sys.path setup — ensure both data_processing siblings and the rfb_core
# package (in scripts/) are importable regardless of working directory.
# ---------------------------------------------------------------------------
_HERE    = Path(__file__).parent          # scripts/data_processing/
_SCRIPTS = _HERE.parent                   # scripts/
for _p in (_HERE, _SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

try:
    from collect_impedance_scans import find_scans_for_sns, scan_all_impedance_files  # noqa: E402
    _IMPEDANCE_AVAILABLE = True
except ImportError:
    _IMPEDANCE_AVAILABLE = False

# Use the shared scanner from rfb_core when available; fall back to the
# local implementation below so this script remains self-contained.
try:
    from rfb_core.scanners import iter_files_fast as _rfb_iter_files_fast  # noqa: E402
    _HAS_RFB_CORE = True
except ImportError:
    _HAS_RFB_CORE = False


def file_hash(path: Path) -> str:
    """Return md5 hash of the file at *path*.
    Used to detect duplicate content and avoid redundant copies.
    """
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()

BASE_PATH = Path(r'O:\Operations\Christian\NCMR-1044\M5118')
STAGING_DIR = BASE_PATH / "staging"

# optional JSON configuration files.
# Preference order:
#   1) repo-root consolidate_config.json
#   2) script-local consolidate_config.json
# Example contents:
# {
#     "units": ["041661", "041662"]
# }
CONFIG_PATHS = [
    Path(__file__).resolve().parents[2] / "consolidate_config.json",
    Path(__file__).parent / "consolidate_config.json",
]

def load_config_units():
    """Return a set of serial numbers read from the first available config file."""
    for config_path in CONFIG_PATHS:
        if not config_path.exists():
            continue
        try:
            # Read with utf-8-sig so BOMs (e.g. from PowerShell) don't break parsing
            with open(config_path, "r", encoding="utf-8-sig") as cf:
                data = json.load(cf)
            units = {str(u) for u in data.get("units", [])}
            print(f"Loaded {len(units)} unit filters from: {config_path}")
            return units
        except Exception as e:
            print(f"Warning: failed to read config {config_path}: {e}")
    return set()

# the set will be populated from command‑line arguments if the user passes
# '--units 041661,041662'. leave empty for no filtering.
LIMIT_UNITS = set()

# Number of parallel worker threads for file copies.  Network shares benefit
# from higher concurrency; tune down if the share throttles connections.
MAX_COPY_WORKERS = 8

# ---------------------------------------------------------------------------
# Impedance scan staging
# ---------------------------------------------------------------------------
# Root directory that holds the flat impedance scan CSV files.
IMPEDANCE_SRC_ROOT = Path(r"O:\Transducers\Impedance Scans")

# Set to False to skip impedance scan collection for this run.
COLLECT_IMPEDANCE_SCANS = True

# Regex to extract unit and cycle from RFB-generated filenames (typically the
# octiv CSVs contain the cycle number in their name)
OCTIV_NAME_RE = re.compile(
    r"^(?P<unit>.+?)[_-](?P<cycle>\d+).*octiv.*\.csv$",
    re.IGNORECASE
)

# fallback regex: first token is serial, second numeric token is cycle (optional)
GENERIC_NAME_RE = re.compile(
    r"^(?P<unit>[^_-]+)(?:[-_](?P<cycle>\d+))?",
    re.IGNORECASE,
)


@functools.lru_cache(maxsize=None)
def infer_test_source(dir_path: Path, base: Path) -> str:
    """
    Return the test-source label for *dir_path*.

    Cached per (dir_path, base) pair — all files in the same directory share
    the same label, so we only compute it once per directory.

    e.g., '.../originalTesting/...' -> 'original'
          '.../debugTesting/...'     -> 'debug'
          '.../NCMR-1044 Retesting/...' -> 'retest'
    """
    try:
        rel = dir_path.relative_to(base)
        for part in rel.parts:
            folder = part.lower()
            if "retest" in folder:
                return "retest"
            elif "original" in folder:
                return "original"
            elif "debug" in folder:
                return "debug"
    except ValueError:
        pass
    return "unknown"


if _HAS_RFB_CORE:
    # Delegate to the shared implementation in rfb_core.scanners.
    iter_files_fast = _rfb_iter_files_fast
else:
    def iter_files_fast(base: Path):
        """Yield (Path, os.stat_result) for every file under *base*.

        Fallback implementation used when rfb_core is not on sys.path.
        Uses os.scandir so the DirEntry stat cache is reused — avoids a
        separate network round-trip per file vs os.walk + getmtime.
        Permission-denied directories are silently skipped.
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


def _do_copy(src: Path, dst: Path, orig_name: str, unit: str, cycle,
             test_source: str, run_number: int, mod_time: float, ctime):
    """Copy *src* to *dst* and return a manifest-row dict.

    Raises on failure so the caller can catch and log it.
    Accepts pre-fetched mod_time and ctime to avoid redundant stat calls.
    """
    shutil.copy2(src, dst)
    copied_time = datetime.now()
    return {
        "original_path": str(src),
        "original_name": orig_name,
        "staged_path":   str(dst),
        "new_name":      dst.name,
        "unit":          unit,
        "cycle":         cycle,
        "test_source":   test_source,
        "run_number":    run_number,
        "mod_time":      datetime.fromtimestamp(mod_time).isoformat() if mod_time else "",
        "create_time":   datetime.fromtimestamp(ctime).isoformat() if ctime else "",
        "copied_time":   copied_time.isoformat(),
    }


def _collect_impedance_to_staging(units: set, staging_dir: Path) -> list:
    """Copy impedance scan CSVs for *units* into staging/{unit}/impedance_scans/.

    Staged filenames use a consistent convention so the dashboard loader has
    a single unambiguous pattern to match:

        {unit}_impedance.csv            — original scan (no retest suffix)
        {unit}_impedance_{suffix}.csv   — retest (e.g. _r, _R-1, _-2)

    Parameters
    ----------
    units       : set of normalized serial-number strings.  Pass an empty set
                  to stage every scan file found under IMPEDANCE_SRC_ROOT.
    staging_dir : root of the existing staging tree (STAGING_DIR).

    Returns
    -------
    list of dict  — manifest rows (written to impedance_manifest.csv by caller)
    """
    if not _IMPEDANCE_AVAILABLE:
        print("  WARNING: collect_impedance_scans module not found; "
              "skipping impedance staging.")
        return []

    if not IMPEDANCE_SRC_ROOT.exists():
        print(f"  WARNING: impedance scan root not found, skipping: "
              f"{IMPEDANCE_SRC_ROOT}")
        return []

    print(f"\nCollecting impedance scans from: {IMPEDANCE_SRC_ROOT}")
    if units:
        print(f"  Filtering to {len(units)} unit(s) from config")

    # Single-pass directory scan — builds lookup for all requested SNs.
    if units:
        scan_map = find_scans_for_sns(units, IMPEDANCE_SRC_ROOT)
    else:
        scan_map = scan_all_impedance_files(IMPEDANCE_SRC_ROOT)

    found_units = sum(1 for files in scan_map.values() if files)
    total_files = sum(len(files) for files in scan_map.values())
    retest_files = sum(
        sum(1 for f in files if f.is_retest) for files in scan_map.values()
    )
    print(f"  {total_files} scan files across {found_units} unit(s) "
          f"({retest_files} retests)")

    manifest_rows: list = []
    copied_count = 0
    error_count = 0

    for sn, scan_files in sorted(scan_map.items()):
        if not scan_files:
            continue

        imp_dir = staging_dir / sn / "impedance_scans"
        imp_dir.mkdir(parents=True, exist_ok=True)

        for isf in scan_files:
            # Consistent destination name: {sn}_impedance[_{suffix}].csv
            if isf.suffix:
                dest_name = f"{sn}_impedance_{isf.suffix}.csv"
            else:
                dest_name = f"{sn}_impedance.csv"
            dest_path = imp_dir / dest_name

            status = ""
            error  = ""
            try:
                shutil.copy2(isf.path, dest_path)
                status = "copied"
                copied_count += 1
                try:
                    rel = dest_path.relative_to(staging_dir)
                except ValueError:
                    rel = dest_path
                print(f"  {isf.path.name:42s}  ->  {rel}")
            except Exception as exc:
                status = "error"
                error  = str(exc)
                error_count += 1
                print(f"  ERROR copying {isf.path.name}: {exc}")

            manifest_rows.append({
                "original_path": str(isf.path),
                "original_name": isf.path.name,
                "staged_path":   str(dest_path),
                "new_name":      dest_name,
                "unit":          sn,
                "is_retest":     isf.is_retest,
                "retest_suffix": isf.suffix,
                "mtime":         isf.mtime_iso,
                "copied_time":   datetime.now().isoformat(),
                "status":        status,
                "error":         error,
            })

    print(f"  Impedance staging done: copied={copied_count}  errors={error_count}")
    return manifest_rows


def main():
    # load unit limiter from configuration file (if present)
    global LIMIT_UNITS
    LIMIT_UNITS = load_config_units()

    if not BASE_PATH.exists():
        raise SystemExit(f"Base path does not exist: {BASE_PATH}")

    # always start with a clean staging directory to avoid leftovers from
    # previous runs; the dataset is large so we don't want stale files or
    # naming collisions to persist.
    if STAGING_DIR.exists():
        print(f"Removing existing staging folder: {STAGING_DIR}")
        try:
            shutil.rmtree(STAGING_DIR)
        except Exception as e:
            print(f"Warning: failed to remove old staging: {e}")
    STAGING_DIR.mkdir(exist_ok=True)

    manifest_rows: list = []

    # ------------------------------------------------------------------ scan
    # groups[(unit, test_source)] = [(file_path, mod_time, cycle, folder, ctime)]
    # iter_files_fast uses os.scandir so mtime/ctime come from the cached
    # DirEntry stat — no extra network round-trip per file.
    groups: dict = defaultdict(list)
    staging_str_lower = str(STAGING_DIR).lower()

    print(f"Scanning {BASE_PATH} for relevant files...")
    if LIMIT_UNITS:
        print(f"  (limiting to units: {', '.join(sorted(LIMIT_UNITS))})")

    count = 0
    for file_path, stat in iter_files_fast(BASE_PATH):
        # skip anything already inside staging
        if str(file_path).lower().startswith(staging_str_lower):
            continue
        ext = file_path.suffix.lower()
        if ext not in {".csv", ".mat", ".log", ".rfb", ".txt"}:
            continue

        filename = file_path.name
        name_only = file_path.stem
        m = OCTIV_NAME_RE.match(filename)
        if m:
            unit = m.group("unit")
            cycle = int(m.group("cycle"))
        else:
            mg = GENERIC_NAME_RE.match(name_only)
            if not mg:
                continue
            unit = mg.group("unit")
            cycle = int(mg.group("cycle")) if mg.group("cycle") else None

        if LIMIT_UNITS and unit not in LIMIT_UNITS:
            continue

        # infer_test_source is lru_cache'd per directory — one call per folder
        test_source = infer_test_source(file_path.parent, BASE_PATH)
        groups[(unit, test_source)].append(
            (file_path, stat.st_mtime, cycle, file_path.parent, stat.st_ctime)
        )
        count += 1

    print(f"Found {count} files of interest")

    # ----------------------------------------------- plan all copy jobs first
    # Separating planning (pure metadata) from execution (I/O) allows the copy
    # phase to run in parallel without any data-race concerns on the job list.
    # copy_jobs: (src, dst, orig_name, unit, cycle, test_source, run_number,
    #              mod_time, ctime)
    copy_jobs: list = []

    for (unit, test_source), items in sorted(groups.items()):
        folder_map: dict = defaultdict(list)
        for fp, mtime, cycle, folder, ctime in items:
            folder_map[folder].append((fp, mtime, cycle, folder, ctime))

        # sort folders by the earliest mod time of any file they contain
        sorted_folders = sorted(
            folder_map.items(),
            key=lambda kv: min(x[1] for x in kv[1])
        )

        for run_number, (folder, folder_items) in enumerate(sorted_folders, start=1):
            unit_dir = STAGING_DIR / unit
            if test_source == "original":
                run_dir = unit_dir / "original"
            else:
                run_dir = unit_dir / f"{test_source}_run{run_number}"
            run_dir.mkdir(parents=True, exist_ok=True)

            # One scandir pass gives us name + mtime + ctime for every sibling
            all_folder_files: dict = {}
            try:
                with os.scandir(folder) as it:
                    for entry in it:
                        try:
                            if entry.is_file(follow_symlinks=False):
                                p = Path(entry.path)
                                st = entry.stat()
                                all_folder_files[p] = (entry.name, st.st_mtime, st.st_ctime)
                        except OSError:
                            pass
            except Exception as e:
                print(f"  WARNING: could not list folder {folder}: {e}")
                continue

            already_queued: set = set()
            run_summaries_queued: set = set()

            for fp, mtime, cycle, _, ctime in sorted(
                folder_items, key=lambda x: (x[1], x[2] if x[2] is not None else -1)
            ):
                if fp in already_queued:
                    continue

                filename = fp.name
                if cycle is not None:
                    new_base = f"{unit}_{test_source}_run{run_number}_cycle{cycle}"
                else:
                    new_base = f"{unit}_{test_source}_run{run_number}"
                new_path = run_dir / f"{new_base}{fp.suffix}"

                copy_jobs.append((fp, new_path, filename, unit, cycle,
                                   test_source, run_number, mtime, ctime))
                already_queued.add(fp)

                uc_stem = unit if cycle is None else f"{unit}_{cycle}"
                uc_stem_norm = uc_stem.replace('-', '_')

                for q, (qname, qmtime, qctime) in all_folder_files.items():
                    if q in already_queued:
                        continue
                    qstem = q.stem
                    qsfx = q.suffix
                    qsfx_lower = qsfx.lower()

                    is_run_summary = (qsfx_lower in {'.mat', '.csv'} and qstem == unit)
                    if is_run_summary:
                        if qsfx_lower in run_summaries_queued:
                            continue
                        run_summaries_queued.add(qsfx_lower)
                        run_level_base = f"{unit}_{test_source}_run{run_number}"
                        dst_path = run_dir / f"{run_level_base}{qsfx}"
                        copy_jobs.append((q, dst_path, qname, unit, None,
                                          test_source, run_number, qmtime, qctime))
                        already_queued.add(q)
                        continue

                    qstem_norm = qstem.replace('-', '_')
                    qstem_lower = qstem_norm.lower()
                    if (qstem_norm == uc_stem_norm or
                            qstem_lower.startswith(f"{uc_stem_norm}_")):
                        suffix_log = "_log" if "_log" in qstem_lower else ""
                        dst_name = f"{new_base}{suffix_log}{qsfx}"
                        dst_path = run_dir / dst_name
                        copy_jobs.append((q, dst_path, qname, unit, cycle,
                                          test_source, run_number, qmtime, qctime))
                        already_queued.add(q)

    # ---------------------------------------------- parallel copy execution
    workers = min(MAX_COPY_WORKERS, len(copy_jobs)) if copy_jobs else 1
    print(f"Copying {len(copy_jobs)} files with up to {workers} parallel workers...")
    renamed_count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(_do_copy, *job): job for job in copy_jobs}
        for future in concurrent.futures.as_completed(future_map):
            job = future_map[future]
            orig_name, dst = job[2], job[1]
            try:
                row = future.result()
                if row:
                    manifest_rows.append(row)
                    renamed_count += 1
                    print(f"  {orig_name:50s} -> {dst.relative_to(STAGING_DIR)}")
            except Exception as e:
                print(f"  ERROR copying {orig_name}: {e}")

    # -------------------------------------------------------- write manifest
    manifest_path = STAGING_DIR / "manifest.csv"
    if manifest_rows:
        fieldnames = [
            "original_path", "original_name", "staged_path", "new_name",
            "unit", "cycle", "test_source", "run_number",
            "mod_time", "create_time", "copied_time",
        ]
        try:
            with open(manifest_path, "w", newline="", encoding="utf-8") as mf:
                writer = csv.DictWriter(mf, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(manifest_rows)  # single batch write
            print(f"Manifest written to: {manifest_path.resolve()}")
        except Exception as e:
            print(f"Warning: failed to write manifest: {e}")

    # ----------------------------------------- impedance scan collection
    imp_manifest_rows: list = []
    if COLLECT_IMPEDANCE_SCANS:
        imp_manifest_rows = _collect_impedance_to_staging(LIMIT_UNITS, STAGING_DIR)

        if imp_manifest_rows:
            imp_manifest_path = STAGING_DIR / "impedance_manifest.csv"
            imp_fieldnames = [
                "original_path", "original_name", "staged_path", "new_name",
                "unit", "is_retest", "retest_suffix", "mtime", "copied_time",
                "status", "error",
            ]
            try:
                with open(imp_manifest_path, "w", newline="",
                          encoding="utf-8") as mf:
                    writer = csv.DictWriter(mf, fieldnames=imp_fieldnames)
                    writer.writeheader()
                    writer.writerows(imp_manifest_rows)
                print(f"Impedance manifest written to: "
                      f"{imp_manifest_path.resolve()}")
            except Exception as e:
                print(f"Warning: failed to write impedance manifest: {e}")

    imp_copied = sum(1 for r in imp_manifest_rows if r.get("status") == "copied")

    print("=" * 72)
    print(f"Consolidated {renamed_count} RFB files to: {STAGING_DIR.resolve()}")
    if COLLECT_IMPEDANCE_SCANS:
        print(f"Staged       {imp_copied} impedance scan files")
    print("=" * 72)
    print("\nStaging layout per unit:")
    print("  staging/{unit}/original/            <- RFB octiv / log files")
    print("  staging/{unit}/{src}_run{N}/         <- RFB debug / retest runs")
    print("  staging/{unit}/impedance_scans/     <- impedance scan CSVs")
    print("\nNext steps:")
    print(f"  rfb_plotter_poly.py  --input-dir {STAGING_DIR}")
    print(f"  impedance_dashboard.py  --staging-dir {STAGING_DIR}")


if __name__ == "__main__":
    main()
