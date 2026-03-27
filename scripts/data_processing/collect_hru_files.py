#!/usr/bin/env python3
"""NCMR-1026 HRU reconciliation + artifact staging.

Pipeline (single run):
1) Load unit population (xlsm/csv) and preserve all original columns including status and reject codes.
2) Load compiled HRU dataset and derive earliest/latest test times per (lot,sn6).
3) Scan HRU artifact repository efficiently, parse filenames, and stage matching artifacts.
4) Detect potential undocumented retests (multiple compiled timestamps and/or multiple artifact timestamps).
5) Write consolidated outputs:
   - artifact_manifest.csv
   - unit_summary.csv (sortable/filterable in Excel)
   - exceptions.csv
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


# ============================================================
# CONFIG (constant-driven)
# ============================================================

# Debug profile for quick iteration testing
DEBUG_PROFILE = False

SRC_ROOT = r"O:\Transducers\Uniformity Scan Data\High Resolution Uniformity"
DST_ROOT = r"O:\Operations\Christian\localWork\NCMR-1026\unit-test-data"

ROOT = Path(__file__).resolve().parents[2]
UNIT_POPULATION_XLSM = ROOT / "reference" / "Transducer data 02-05-2026.xlsm"
UNIT_POPULATION_CSV_FALLBACK = ROOT / "reference" / "Transducer data 02-05-2026.csv"
COMPILED_HRU_CSV = ROOT / "reference" / "ALL_UR_data.csv"
MRB_XLSX = ROOT / "reference" / "NCMR-1026_Lots _in_MRB 1.xlsx"

# File handling / staging
ALLOWED_EXTS = {".mat", ".pdf", ".csv"}
SCAN_RECURSIVE = False if DEBUG_PROFILE else True
SCAN_NEWEST_FIRST = True if DEBUG_PROFILE else False
DRY_RUN = True
OVERWRITE_IF_EXISTS = False
MAX_MATCHED_FILES = 1500 if DEBUG_PROFILE else 0

# Status updates
PRECOUNT_FILES = False if DEBUG_PROFILE else False
STATUS_EVERY_N = 10 if DEBUG_PROFILE else 2000
STATUS_EVERY_SEC = 0.5 if DEBUG_PROFILE else 1.0

# Staging completeness rule
REQUIRE_MAT = True
REQUIRE_PDF = True
REQUIRE_CSV = False


# ============================================================
# Parsing and normalization
# ============================================================

DT_TOKEN_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<!\d)(\d{2}[A-Za-z]{3}\d{4}\d{6})(?!\d)"), "%d%b%Y%H%M%S"),
    (re.compile(r"(?<!\d)(\d{14})(?!\d)"), "%Y%m%d%H%M%S"),
]

LOT_PATTERNS = [
    re.compile(r"(?<![A-Za-z0-9])D([MP]\d{4,7})(?![A-Za-z0-9])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9])([MP]\d{4,7})(?![A-Za-z0-9])", re.IGNORECASE),
]
SN6_PATTERN = re.compile(r"(?<!\d)(\d{6})(?!\d)")


@dataclass
class ParsedArtifact:
    lot: str | None
    sn6: str | None
    timestamp_token: str | None
    timestamp_iso: str | None
    extension: str
    parse_status: str
    parse_error: str
    lot_source: str = "filename"


def _canon_col(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _find_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    cmap = {_canon_col(c): c for c in df.columns}
    for cand in candidates:
        key = _canon_col(cand)
        if key in cmap:
            return cmap[key]
    return None


def normalize_lot(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().upper()
    if not text:
        return None

    m = re.search(r"(?<![A-Za-z0-9])([MP]\d{4,7})(?![A-Za-z0-9])", text)
    if m:
        return m.group(1)
    m = re.search(r"(?<![A-Za-z0-9])D([MP]\d{4,7})(?![A-Za-z0-9])", text)
    if m:
        return m.group(1)
    return None


def normalize_sn6(value: Any) -> str | None:
    """Extract and normalize serial number to 6-digit zero-padded string."""
    if value is None:
        return None
    text = str(value).strip()
    # Try 6-digit pattern first
    m = re.search(r"(?<!\d)(\d{6})(?!\d)", text)
    if m:
        return m.group(1)
    # Try 5-digit pattern and zero-pad to 6 digits
    m = re.search(r"(?<!\d)(\d{5})(?!\d)", text)
    if m:
        return m.group(1).zfill(6)
    # Try any 4-6 digit number and zero-pad
    m = re.search(r"(?<!\d)(\d{4,6})(?!\d)", text)
    if m:
        return m.group(1).zfill(6)
    return None


def parse_timestamp_token(filename: str) -> tuple[str | None, str | None, str | None]:
    """Return (token, iso, error)."""
    for pat, dtfmt in DT_TOKEN_PATTERNS:
        m = pat.search(filename)
        if not m:
            continue
        token = m.group(1)
        try:
            if dtfmt == "%d%b%Y%H%M%S":
                token_norm = token[:2] + token[2:5].title() + token[5:]
                dt = datetime.strptime(token_norm, dtfmt)
            else:
                dt = datetime.strptime(token, dtfmt)
            return token, dt.isoformat(sep=" "), None
        except Exception as e:
            return token, None, repr(e)
    return None, None, "timestamp token not found"


def parse_artifact_filename(path: Path) -> ParsedArtifact:
    name = path.name
    ext = path.suffix.lower()

    if ext not in ALLOWED_EXTS:
        return ParsedArtifact(None, None, None, None, ext, "unparsed", "unsupported extension")

    lot = None
    for lp in LOT_PATTERNS:
        m = lp.search(name)
        if m:
            lot = normalize_lot(m.group(0))
            if lot:
                break

    sn_m = SN6_PATTERN.search(name)
    sn6 = sn_m.group(1) if sn_m else None

    ts_token, ts_iso, ts_err = parse_timestamp_token(name)

    # Allow parsing with sn6 + timestamp (lot optional - can be looked up from population)
    if sn6 and ts_token:
        lot_src = "filename" if lot else "pending_lookup"
        return ParsedArtifact(lot, sn6, ts_token, ts_iso, ext, "parsed", "", lot_src)

    reason = []
    if not sn6:
        reason.append("sn6")
    if not ts_token:
        reason.append("timestamp")
    if ts_err and ts_token:
        reason.append(f"timestamp_parse:{ts_err}")

    return ParsedArtifact(lot, sn6, ts_token, ts_iso, ext, "unparsed", "missing " + ",".join(reason), "none")


def looks_like_hru_artifact(name: str) -> bool:
    low = name.lower()
    return low.startswith("xdcr") or ("xdcr" in low and any(low.endswith(e) for e in ALLOWED_EXTS))


def make_unique_dest(dest_file: Path) -> Path:
    if OVERWRITE_IF_EXISTS or not dest_file.exists():
        return dest_file
    stem, suffix, parent = dest_file.stem, dest_file.suffix, dest_file.parent
    for i in range(1, 1_000_000):
        cand = parent / f"{stem}_copy{i}{suffix}"
        if not cand.exists():
            return cand
    return parent / f"{stem}_{os.getpid()}{suffix}"


def iter_files_fast(root: Path, recursive: bool = True, newest_first: bool = False):
    if not recursive:
        try:
            with os.scandir(root) as it:
                entries = [(entry, entry.stat().st_mtime) for entry in it if entry.is_file(follow_symlinks=False)]
                if newest_first:
                    entries.sort(key=lambda x: x[1], reverse=True)
                for entry, _ in entries:
                    yield Path(entry.path)
        except OSError:
            return
        return

    # For recursive, collect all files first, then sort by mtime if needed
    if newest_first:
        all_files = []
        stack = [root]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(Path(entry.path))
                            elif entry.is_file(follow_symlinks=False):
                                try:
                                    all_files.append((Path(entry.path), entry.stat().st_mtime))
                                except OSError:
                                    pass
                        except OSError:
                            pass
            except OSError:
                pass
        # Sort by mtime descending (newest first)
        all_files.sort(key=lambda x: x[1], reverse=True)
        for fpath, _ in all_files:
            yield fpath
        return

    # Original fast iteration for oldest-first or when order doesn't matter
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            yield Path(entry.path)
                    except OSError:
                        continue
        except OSError:
            continue


# ============================================================
# Data loading / reconciliation
# ============================================================


def load_unit_population() -> pd.DataFrame:
    if UNIT_POPULATION_XLSM.exists():
        df = pd.read_excel(UNIT_POPULATION_XLSM, engine="openpyxl")
    elif UNIT_POPULATION_CSV_FALLBACK.exists():
        df = pd.read_csv(UNIT_POPULATION_CSV_FALLBACK, encoding="utf-8-sig")
    else:
        raise FileNotFoundError(
            f"Unit population input not found at {UNIT_POPULATION_XLSM} or {UNIT_POPULATION_CSV_FALLBACK}"
        )

    lot_col = _find_col(df, ["Lot Number", "Lot"])
    sn_col = _find_col(df, ["Serial Number", "SN", "Serial"])
    status_col = _find_col(df, ["Status"])
    reject_code_col = _find_col(df, ["Reject Code", "RejectCode"])
    
    if lot_col is None or sn_col is None:
        raise KeyError("Could not find Lot Number / Serial Number columns in unit population input")

    # Build clean output with only needed columns
    out = pd.DataFrame()
    out["lot"] = df[lot_col].map(normalize_lot)
    out["sn6"] = df[sn_col].map(normalize_sn6)
    
    # Preserve status and reject code if present
    if status_col:
        out["status"] = df[status_col]
    if reject_code_col:
        out["reject_code"] = df[reject_code_col]
    
    return out


def load_compiled_hru_dataset() -> pd.DataFrame:
    if not COMPILED_HRU_CSV.exists():
        raise FileNotFoundError(f"Compiled HRU CSV not found: {COMPILED_HRU_CSV}")

    df = pd.read_csv(COMPILED_HRU_CSV, encoding="utf-8-sig", low_memory=False)
    lot_col = _find_col(df, ["Lot Number", "LotNo", "Lot"])
    sn_col = _find_col(df, ["Serial Number", "SN", "Serial"])
    testtime_col = _find_col(df, ["TestTime", "Test Time", "Timestamp", "DateTime"])

    if lot_col is None or sn_col is None or testtime_col is None:
        raise KeyError("Compiled HRU dataset is missing Lot/SN/TestTime columns")

    out = df.copy()
    out["lot"] = out[lot_col].map(normalize_lot)
    out["sn6"] = out[sn_col].map(normalize_sn6)
    out["test_time"] = pd.to_datetime(out[testtime_col], errors="coerce")
    out = out.dropna(subset=["lot", "sn6", "test_time"])
    return out


def build_compiled_aggregate(compiled_df: pd.DataFrame) -> pd.DataFrame:
    agg = (
        compiled_df.groupby(["lot", "sn6"], as_index=False)
        .agg(
            earliest_test_time=("test_time", "min"),
            latest_test_time=("test_time", "max"),
            distinct_test_time_count=("test_time", lambda s: s.nunique(dropna=True)),
        )
    )
    return agg


def load_mrb_product_mapping() -> dict:
    """Load lot-to-product mapping from MRB file.
    
    Returns dict: {lot -> {"product_type": "SBA-0011", "description": "TRANSDUCER ASSEMBLY, 6MM"}}
    """
    if not MRB_XLSX.exists():
        print(f"⚠️  MRB file not found: {MRB_XLSX}, skipping product mapping")
        return {}
    
    try:
        df = pd.read_excel(MRB_XLSX, engine="openpyxl")
    except Exception as e:
        print(f"⚠️  Failed to read MRB file: {e}")
        return {}
    
    # Normalize column names
    df.columns = [str(c).strip().lower() for c in df.columns]
    
    # Find relevant columns
    item_col = None
    desc_col = None
    lot_col = None
    
    for col in df.columns:
        if "item" in col:
            item_col = col
        elif "description" in col and desc_col is None:
            desc_col = col
        elif "lot" in col or "serial" in col:
            lot_col = col
    
    if item_col is None or desc_col is None or lot_col is None:
        print(f"⚠️  Could not find required columns in MRB file")
        return {}
    
    mapping = {}
    for _, row in df.iterrows():
        lot = str(row[lot_col]).strip() if pd.notna(row[lot_col]) else None
        product_type = str(row[item_col]).strip() if pd.notna(row[item_col]) else None
        product_desc = str(row[desc_col]).strip() if pd.notna(row[desc_col]) else None
        
        if lot and product_type:
            mapping[lot] = {"product_type": product_type, "description": product_desc}
    
    return mapping


def extract_hru_metrics_from_csv(csv_path: Path) -> dict:
    """Extract all HRU test metrics from CSV file.
    
    Returns dict with keys: ur_value, frequency_mhz, integrated_power_w, 
                           mean_distance_mm, voltage_mv, sensitivity_mv_mpa
    """
    result = {
        "ur_value": None,
        "frequency_mhz": None,
        "integrated_power_w": None,
        "mean_distance_mm": None,
        "voltage_mv": None,
        "sensitivity_mv_mpa": None,
    }
    
    try:
        df = pd.read_csv(csv_path, nrows=1, encoding="utf-8-sig")
        
        # Normalize column names for searching
        col_map = {str(col).strip().lower(): col for col in df.columns}
        
        # Extract each metric
        if " ur" in col_map or "ur" in col_map:
            key = col_map.get(" ur") or col_map.get("ur")
            val = df[key].iloc[0]
            result["ur_value"] = val if pd.notna(val) else None
        
        if " frequency(mhz)" in col_map or "frequency(mhz)" in col_map:
            key = col_map.get(" frequency(mhz)") or col_map.get("frequency(mhz)")
            val = df[key].iloc[0]
            result["frequency_mhz"] = val if pd.notna(val) else None
        
        if " integrated power(w)" in col_map or "integrated power(w)" in col_map:
            key = col_map.get(" integrated power(w)") or col_map.get("integrated power(w)")
            val = df[key].iloc[0]
            result["integrated_power_w"] = val if pd.notna(val) else None
        
        if " mean distance(mm)" in col_map or "mean distance(mm)" in col_map:
            key = col_map.get(" mean distance(mm)") or col_map.get("mean distance(mm)")
            val = df[key].iloc[0]
            result["mean_distance_mm"] = val if pd.notna(val) else None
        
        if " voltage(mv)" in col_map or "voltage(mv)" in col_map:
            key = col_map.get(" voltage(mv)") or col_map.get("voltage(mv)")
            val = df[key].iloc[0]
            result["voltage_mv"] = val if pd.notna(val) else None
        
        if " sensitivity(mv/mpa)" in col_map or "sensitivity(mv/mpa)" in col_map:
            key = col_map.get(" sensitivity(mv/mpa)") or col_map.get("sensitivity(mv/mpa)")
            val = df[key].iloc[0]
            result["sensitivity_mv_mpa"] = val if pd.notna(val) else None
        
        return result
    except Exception:
        return result


# ============================================================
# Main execution
# ============================================================


def main() -> None:
    t0 = time.time()
    src_root = Path(SRC_ROOT)
    dst_root = Path(DST_ROOT)
    dst_root.mkdir(parents=True, exist_ok=True)

    if not src_root.exists():
        raise SystemExit(f"Source root does not exist: {src_root}")

    units_df = load_unit_population()
    compiled_df = load_compiled_hru_dataset()
    compiled_agg = build_compiled_aggregate(compiled_df)

    # Build SN->lot lookup from unit population (for SN-only filenames)
    sn_to_lot = units_df.groupby("sn6")["lot"].first().to_dict()
    
    # Load product mapping from MRB file
    mrb_mapping = load_mrb_product_mapping()

    in_scope = units_df.dropna(subset=["lot", "sn6"]).copy()
    scope_keys = {(r.lot, r.sn6) for r in in_scope.itertuples(index=False)}

    print("=" * 88)
    print("NCMR-1026 HRU RECONCILIATION RUN")
    print(f"Source root:          {src_root}")
    print(f"Destination root:     {dst_root}")
    print(f"Unit population rows: {len(units_df):,}")
    print(f"Scope keys (lot,sn6): {len(scope_keys):,}")
    print(f"Compiled HRU rows:    {len(compiled_df):,}")
    print(f"Dry run:              {DRY_RUN}")
    print("=" * 88)

    total_files = None
    if PRECOUNT_FILES:
        total_files = sum(1 for _ in iter_files_fast(src_root, recursive=SCAN_RECURSIVE, newest_first=SCAN_NEWEST_FIRST))

    artifact_rows: list[dict[str, Any]] = []
    parse_fail_rows: list[dict[str, Any]] = []
    last_status = 0.0
    processed = 0
    matched = 0
    copied = 0
    copy_errors = 0

    for p in iter_files_fast(src_root, recursive=SCAN_RECURSIVE, newest_first=SCAN_NEWEST_FIRST):
        processed += 1
        ext = p.suffix.lower()
        if ext not in ALLOWED_EXTS:
            continue

        parsed = parse_artifact_filename(p)

        if parsed.parse_status != "parsed":
            if looks_like_hru_artifact(p.name):
                parse_fail_rows.append(
                    {
                        "exception_type": "artifact_parse_failure",
                        "lot": parsed.lot,
                        "sn6": parsed.sn6,
                        "source_full_path": str(p),
                        "details": parsed.parse_error,
                    }
                )
            continue

        # If lot is missing from filename, try to look it up from population
        if parsed.lot_source == "pending_lookup" and parsed.sn6:
            if parsed.sn6 in sn_to_lot:
                parsed.lot = sn_to_lot[parsed.sn6]
                parsed.lot_source = "population_lookup"
            else:
                parse_fail_rows.append(
                    {
                        "exception_type": "sn_not_in_population",
                        "lot": None,
                        "sn6": parsed.sn6,
                        "source_full_path": str(p),
                        "details": f"SN {parsed.sn6} not found in unit population",
                    }
                )
                continue

        key = (parsed.lot, parsed.sn6)
        if key not in scope_keys:
            continue

        matched += 1
        dst = make_unique_dest(dst_root / p.name)
        copy_status = "skipped_dry_run" if DRY_RUN else "copied"
        verify_status = "not_run" if DRY_RUN else "size_match"
        err = ""

        src_stat = None
        src_size = -1
        src_mtime = None
        try:
            src_stat = p.stat()
            src_size = src_stat.st_size
            src_mtime = datetime.fromtimestamp(src_stat.st_mtime).isoformat(sep=" ")
        except Exception as e:
            err = f"source_stat_error: {e!r}"

        dest_mtime = None
        ur_value = None
        if not DRY_RUN:
            try:
                shutil.copy2(p, dst)
                copied += 1
                dst_stat = dst.stat()
                dest_mtime = datetime.fromtimestamp(dst_stat.st_mtime).isoformat(sep=" ")
                if src_size >= 0 and dst_stat.st_size != src_size:
                    verify_status = "size_mismatch"
                else:
                    verify_status = "size_match"
            except Exception as e:
                copy_status = "error"
                verify_status = "not_verified"
                copy_errors += 1
                err = repr(e)
        
        # Extract all HRU metrics from CSV files
        hru_metrics = {}
        if p.suffix.lower() == ".csv" and verify_status != "not_verified":
            hru_metrics = extract_hru_metrics_from_csv(p)
        
        # Get product info from MRB mapping
        product_type = None
        product_description = None
        if parsed.lot and parsed.lot in mrb_mapping:
            product_type = mrb_mapping[parsed.lot].get("product_type")
            product_description = mrb_mapping[parsed.lot].get("description")

        artifact_rows.append(
            {
                "lot": parsed.lot,
                "sn6": parsed.sn6,
                "parsed_timestamp_token": parsed.timestamp_token,
                "parsed_timestamp_iso": parsed.timestamp_iso,
                "extension": parsed.extension,
                "ur_value": hru_metrics.get("ur_value"),
                "frequency_mhz": hru_metrics.get("frequency_mhz"),
                "integrated_power_w": hru_metrics.get("integrated_power_w"),
                "mean_distance_mm": hru_metrics.get("mean_distance_mm"),
                "voltage_mv": hru_metrics.get("voltage_mv"),
                "sensitivity_mv_mpa": hru_metrics.get("sensitivity_mv_mpa"),
                "product_type": product_type,
                "product_description": product_description,
                "source_full_path": str(p),
                "destination_full_path": str(dst),
                "file_size_bytes": src_size,
                "source_mtime": src_mtime,
                "destination_mtime": dest_mtime,
                "copy_status": copy_status,
                "verification_status": verify_status,
                "parse_status": parsed.parse_status,
                "parse_error": parsed.parse_error,
                "copy_error": err,
            }
        )

        now = time.time()
        if (processed % STATUS_EVERY_N == 0) or ((now - last_status) >= STATUS_EVERY_SEC):
            elapsed = max(0.001, now - t0)
            rate = processed / elapsed
            if total_files:
                pct = 100.0 * processed / max(1, total_files)
                line = (
                    f"\rProcessed {processed:,}/{total_files:,} ({pct:5.1f}%) | "
                    f"Matched {matched:,} | Copied {copied:,} | Errors {copy_errors:,} | {rate:,.0f} f/s"
                )
            else:
                line = (
                    f"\rProcessed {processed:,} | Matched {matched:,} | "
                    f"Copied {copied:,} | Errors {copy_errors:,} | {rate:,.0f} f/s"
                )
            sys.stdout.write(line)
            sys.stdout.flush()
            last_status = now

        if MAX_MATCHED_FILES and matched >= MAX_MATCHED_FILES:
            break

    print()

    manifest_df = pd.DataFrame(artifact_rows)
    if not manifest_df.empty:
        manifest_df = manifest_df.sort_values(
            ["lot", "sn6", "parsed_timestamp_iso", "extension", "source_full_path"],
            kind="stable",
        )

    stage_agg = pd.DataFrame(columns=["lot", "sn6"])
    if not manifest_df.empty:
        tmp = manifest_df.copy()
        tmp["is_mat"] = tmp["extension"].eq(".mat")
        tmp["is_pdf"] = tmp["extension"].eq(".pdf")
        tmp["is_csv"] = tmp["extension"].eq(".csv")
        stage_agg = (
            tmp.groupby(["lot", "sn6"], as_index=False)
            .agg(
                staged_artifact_count=("source_full_path", "count"),
                staged_has_mat=("is_mat", "max"),
                staged_has_pdf=("is_pdf", "max"),
                staged_has_csv=("is_csv", "max"),
                artifact_distinct_timestamp_count=("parsed_timestamp_iso", lambda s: s.dropna().nunique()),
                artifact_earliest_timestamp=("parsed_timestamp_iso", "min"),
                artifact_latest_timestamp=("parsed_timestamp_iso", "max"),
            )
        )

    # Build UR and product aggregation (one row per unit, taking first non-null values)
    artifact_df = pd.DataFrame(artifact_rows)
    ur_product_agg = (
        artifact_df[artifact_df["ur_value"].notna() | artifact_df["product_type"].notna()]
        .groupby(["lot", "sn6"], as_index=False)
        .agg(
            ur_value=("ur_value", lambda s: s.dropna().iloc[0] if len(s.dropna()) > 0 else None),
            frequency_mhz=("frequency_mhz", lambda s: s.dropna().iloc[0] if len(s.dropna()) > 0 else None),
            integrated_power_w=("integrated_power_w", lambda s: s.dropna().iloc[0] if len(s.dropna()) > 0 else None),
            mean_distance_mm=("mean_distance_mm", lambda s: s.dropna().iloc[0] if len(s.dropna()) > 0 else None),
            voltage_mv=("voltage_mv", lambda s: s.dropna().iloc[0] if len(s.dropna()) > 0 else None),
            sensitivity_mv_mpa=("sensitivity_mv_mpa", lambda s: s.dropna().iloc[0] if len(s.dropna()) > 0 else None),
            product_type=("product_type", lambda s: s.dropna().iloc[0] if len(s.dropna()) > 0 else None),
            product_description=("product_description", lambda s: s.dropna().iloc[0] if len(s.dropna()) > 0 else None),
        )
    )

    unit_summary = units_df.copy()
    unit_summary = unit_summary.merge(compiled_agg, on=["lot", "sn6"], how="left")
    unit_summary = unit_summary.merge(stage_agg, on=["lot", "sn6"], how="left")
    unit_summary = unit_summary.merge(ur_product_agg, on=["lot", "sn6"], how="left")

    unit_summary["has_hru_in_compiled_dataset"] = unit_summary["earliest_test_time"].notna()
    unit_summary["distinct_test_time_count"] = unit_summary["distinct_test_time_count"].fillna(0).astype(int)
    unit_summary["multi_test_flag"] = unit_summary["distinct_test_time_count"] > 1

    for c in ["staged_artifact_count", "artifact_distinct_timestamp_count"]:
        if c not in unit_summary:
            unit_summary[c] = 0
        unit_summary[c] = unit_summary[c].fillna(0).astype(int)

    for c in ["staged_has_mat", "staged_has_pdf", "staged_has_csv"]:
        if c not in unit_summary:
            unit_summary[c] = False
        unit_summary[c] = unit_summary[c].fillna(False).astype(bool)

    unit_summary["artifact_multi_timestamp_flag"] = unit_summary["artifact_distinct_timestamp_count"] > 1

    expected_checks = []
    if REQUIRE_MAT:
        expected_checks.append(unit_summary["staged_has_mat"])
    if REQUIRE_PDF:
        expected_checks.append(unit_summary["staged_has_pdf"])
    if REQUIRE_CSV:
        expected_checks.append(unit_summary["staged_has_csv"])

    if expected_checks:
        complete_mask = expected_checks[0]
        for m in expected_checks[1:]:
            complete_mask = complete_mask & m
        unit_summary["staging_status"] = complete_mask.map({True: "complete", False: "incomplete"})
    else:
        unit_summary["staging_status"] = "complete"

    exceptions_rows: list[dict[str, Any]] = []

    missing_compiled = unit_summary[~unit_summary["has_hru_in_compiled_dataset"]]
    for r in missing_compiled.itertuples(index=False):
        exceptions_rows.append(
            {
                "exception_type": "missing_compiled_dataset_match",
                "lot": r.lot,
                "sn6": r.sn6,
                "source_full_path": "",
                "details": "No HRU row in compiled dataset for (lot,sn6)",
            }
        )

    multi_compiled = unit_summary[unit_summary["multi_test_flag"]]
    for r in multi_compiled.itertuples(index=False):
        exceptions_rows.append(
            {
                "exception_type": "multi_test_flag_compiled",
                "lot": r.lot,
                "sn6": r.sn6,
                "source_full_path": "",
                "details": f"distinct_test_time_count={r.distinct_test_time_count}",
            }
        )

    multi_art = unit_summary[unit_summary["artifact_multi_timestamp_flag"]]
    for r in multi_art.itertuples(index=False):
        exceptions_rows.append(
            {
                "exception_type": "multi_artifact_timestamp_flag",
                "lot": r.lot,
                "sn6": r.sn6,
                "source_full_path": "",
                "details": f"artifact_distinct_timestamp_count={r.artifact_distinct_timestamp_count}",
            }
        )

    exceptions_rows.extend(parse_fail_rows)

    if not manifest_df.empty:
        copy_fail = manifest_df[manifest_df["copy_status"].eq("error")]
        for r in copy_fail.itertuples(index=False):
            exceptions_rows.append(
                {
                    "exception_type": "copy_failure",
                    "lot": r.lot,
                    "sn6": r.sn6,
                    "source_full_path": r.source_full_path,
                    "details": r.copy_error,
                }
            )

    exceptions_df = pd.DataFrame(exceptions_rows)
    if not exceptions_df.empty:
        exceptions_df = exceptions_df.sort_values(["exception_type", "lot", "sn6", "source_full_path"], kind="stable")

    # Build lot detailed timeline (initial vs retest windows)
    single_test = unit_summary[
        (unit_summary["multi_test_flag"] != True)
        & (unit_summary["artifact_multi_timestamp_flag"] != True)
        & (unit_summary["has_hru_in_compiled_dataset"] == True)
        & (unit_summary["earliest_test_time"].notna())
    ].copy()

    retested = unit_summary[
        (unit_summary["multi_test_flag"] == True) | (unit_summary["artifact_multi_timestamp_flag"] == True)
    ].copy()

    # For retested units, use artifact earliest timestamp if available
    if not retested.empty:
        retested["retest_earliest_time"] = retested["artifact_earliest_timestamp"].fillna(
            retested["earliest_test_time"]
        )
        retested["retest_earliest_time"] = pd.to_datetime(retested["retest_earliest_time"], errors="coerce")

    lot_timeline_rows = []
    for lot in sorted(unit_summary["lot"].dropna().unique()):
        lot_single = single_test[single_test["lot"] == lot]
        lot_retested = retested[retested["lot"] == lot]

        # Initial testing metrics (from single-test units only)
        if len(lot_single) > 0:
            earliest_initial = lot_single["earliest_test_time"].min()
            latest_initial = lot_single["earliest_test_time"].max()
            earliest_initial_sn = lot_single[lot_single["earliest_test_time"] == earliest_initial]["sn6"].iloc[0]
            latest_initial_sn = lot_single[lot_single["earliest_test_time"] == latest_initial]["sn6"].iloc[0]
            initial_count = len(lot_single)
        else:
            earliest_initial = None
            latest_initial = None
            earliest_initial_sn = None
            latest_initial_sn = None
            initial_count = 0

        # Retest metrics (from units with multiple tests)
        if len(lot_retested) > 0:
            earliest_retest = lot_retested["retest_earliest_time"].min()
            latest_retest_series = lot_retested["artifact_latest_timestamp"].fillna(lot_retested["earliest_test_time"])
            latest_retest = pd.to_datetime(latest_retest_series, errors="coerce").max()

            earliest_retest_mask = lot_retested["retest_earliest_time"] == earliest_retest
            earliest_retest_sn = (
                lot_retested[earliest_retest_mask]["sn6"].iloc[0] if earliest_retest_mask.any() else None
            )

            latest_retest_dt = pd.to_datetime(latest_retest_series, errors="coerce")
            latest_retest_mask = latest_retest_dt == latest_retest
            latest_retest_sn = lot_retested[latest_retest_mask]["sn6"].iloc[0] if latest_retest_mask.any() else None

            retest_count = len(lot_retested)
        else:
            earliest_retest = None
            latest_retest = None
            earliest_retest_sn = None
            latest_retest_sn = None
            retest_count = 0

        lot_timeline_rows.append(
            {
                "lot": lot,
                "initial_unit_count": initial_count,
                "earliest_initial_test_time": earliest_initial,
                "earliest_initial_test_sn": earliest_initial_sn,
                "latest_initial_test_time": latest_initial,
                "latest_initial_test_sn": latest_initial_sn,
                "retest_unit_count": retest_count,
                "earliest_retest_time": earliest_retest,
                "earliest_retest_sn": earliest_retest_sn,
                "latest_retest_time": latest_retest,
                "latest_retest_sn": latest_retest_sn,
            }
        )

    lot_timeline_df = pd.DataFrame(lot_timeline_rows)
    lot_timeline_df = lot_timeline_df.sort_values("earliest_initial_test_time").reset_index(drop=True)

    artifact_manifest_path = dst_root / "artifact_manifest.csv"
    unit_summary_path = dst_root / "unit_summary.csv"
    exceptions_path = dst_root / "exceptions.csv"
    lot_timeline_path = dst_root / "lot_detailed_timeline.csv"

    manifest_df.to_csv(artifact_manifest_path, index=False)
    unit_summary.to_csv(unit_summary_path, index=False)
    exceptions_df.to_csv(exceptions_path, index=False)
    lot_timeline_df.to_csv(lot_timeline_path, index=False)

    elapsed = time.time() - t0
    print("=" * 88)
    print("RUN COMPLETE")
    print(f"Elapsed seconds:                {elapsed:.1f}")
    print(f"Files scanned:                  {processed:,}")
    print(f"Artifacts matched in scope:     {matched:,}")
    print(f"Artifacts copied:               {copied:,}")
    print(f"Copy errors:                    {copy_errors:,}")
    print(f"Units in population:            {len(unit_summary):,}")
    print(f"Units missing compiled match:   {len(missing_compiled):,}")
    print(f"Units multi-test (compiled):    {len(multi_compiled):,}")
    print(f"Units multi-test (artifact ts): {len(multi_art):,}")
    print("-")
    print(f"artifact_manifest.csv:          {artifact_manifest_path}")
    print(f"unit_summary.csv:               {unit_summary_path}")
    print(f"lot_detailed_timeline.csv:      {lot_timeline_path}")
    print(f"exceptions.csv:                 {exceptions_path}")
    print("=" * 88)


if __name__ == "__main__":
    main()