# RFB Utilities — Architecture Guide

## Overview

This repository is a Python workspace for collecting, consolidating, and
visualising RFB (Radio-Frequency Balloon) transducer test data.  It is
organised around three layers:

```
scripts/
  rfb_core/        ← Reusable core library (parsers + scanners)
  rfb_db/          ← Persistent unit-history index (SQLite)
  data_processing/ ← Consolidation / staging scripts (call rfb_core)
  visualizations/  ← Dashboard & plot scripts (call rfb_core)
  utilities/       ← Misc helper scripts

dev/               ← Debug / verification one-off scripts (not production)
tests/             ← Automated tests
reference/         ← Static reference data files (CSV/XLSM)
```

---

## Layer 1 — `scripts/rfb_core` (reusable library)

All file-discovery and parsing logic lives here.  No side effects, no
hardcoded paths, no I/O beyond reading the files you hand it.

### `rfb_core/models.py` — shared data types

| Class        | Purpose |
|--------------|---------|
| `FileMeta`   | Metadata parsed from a staging filename (`unit_id`, `source`, `run_number`, `cycle`, …) |
| `ScanFile`   | A file path + its `FileMeta` + `mtime` |
| `TestRun`    | All `ScanFile`s for one (unit, run) pair |
| `UnitRecord` | All `TestRun`s + impedance files + HRU files for one unit |

### `rfb_core/scanners.py` — fast file discovery

| Function                    | Returns |
|-----------------------------|---------|
| `iter_files_fast(base)`     | `Iterator[(Path, stat)]` — `os.scandir`-based recursive walk, share-friendly |
| `find_rfb_data_files(base)` | `list[ScanFile]` — CSV / MAT / LOG / RFB / TXT under `base` |
| `find_impedance_files(src)` | `list[ScanFile]` — impedance scan CSVs |
| `find_hru_files(src)`       | `list[ScanFile]` — HRU `xdcr_*` MAT/PDF artifacts |
| `scan_staging_tree(dir)`    | `dict[unit_id, UnitRecord]` — full staging tree aggregated by unit |

### `rfb_core/parsers/` — per-filetype parsers

| Module         | Key public functions |
|----------------|----------------------|
| `filename.py`  | `parse_consolidated_name(path)`, `parse_legacy_octiv_name(path)`, `parse_legacy_rfb_name(path)`, `parse_any_rfb_name(path)` |
| `octiv.py`     | `load_octiv_csv(path)`, `load_octiv_files(paths)`, `looks_like_octiv(path)` |
| `log_file.py`  | `parse_log_file(path)`, `load_log_files(paths)` |
| `rfb_file.py`  | `parse_rfb_file(path)`, `load_rfb_files(paths)` |
| `impedance.py` | `read_impedance_csv(path)`, `load_impedance_files(paths)` |
| `hru.py`       | `parse_hru_filename(path)`, `looks_like_hru(name)`, `normalize_sn6(v)`, `normalize_lot(v)` |

All `load_*_files(paths)` functions return a single `pd.DataFrame` with
normalised columns and metadata columns (`unit_id`, `run_label`, `cycle`)
attached automatically from the filename.

---

## Layer 2 — `scripts/rfb_db` (unit history database)

A **SQLite-backed** persistent index of every unit and its associated test
files.  Designed to answer questions like:

- *"What runs exist for unit 043108?"*
- *"Which units in lot M5118 have original + debug runs?"*
- *"Which units are missing impedance scan data?"*

### Schema

```
units           — one row per unit, summary counts
runs            — one row per (unit, file), all staging files
impedance_scans — one row per impedance CSV
hru_files       — one row per HRU artifact
```

### Quick start

```python
from pathlib import Path
from rfb_db.unit_index import UnitIndex

idx = UnitIndex()                               # opens scripts/rfb_db/rfb_unit_index.db
n   = idx.build_from_staging(Path(r"O:\...\M5118\staging"))
print(f"Indexed {n} units")

# DataFrame overview
df = idx.summary_df()
print(df[["unit_id", "total_runs", "has_impedance", "max_cycle"]])

# Drill into one unit
print(idx.get_unit("043108"))
for row in idx.get_runs("043108"):
    print(row["run_label"], row["file_type"], row["file_path"])

# Find units missing impedance scans
gaps = idx.query(has_impedance=False)
print([u["unit_id"] for u in gaps])

# Export summary to CSV
idx.export_csv(Path("unit_index_summary.csv"))
```

---

## Layer 3 — `scripts/data_processing` (consolidation scripts)

Scripts that **orchestrate** the pipeline.  They call `rfb_core` for
discovery/parsing and `rfb_db` for indexing.

| Script                        | Purpose |
|-------------------------------|---------|
| `consolidate_test_runs.py`    | Scan source tree → rename/copy files into `staging/` with canonical names |
| `collect_impedance_scans.py`  | Collect Bode100 impedance CSVs into staging (also a library used by consolidate) |
| `collect_hru_files.py`        | Stage HRU `xdcr_*` artifacts + write manifest/summary CSVs |
| `prod_RFB_data_mining.py`     | Production data-mining report (uses Win32 ownership; Windows-only) |

**Configuration** is constant-driven (no CLI parser).  Edit the top-level
constants (`BASE_PATH`, `STAGING_DIR`, `DRY_RUN`, etc.) before running.

---

## Layer 4 — `scripts/visualizations` (dashboards)

| Script                   | Purpose |
|--------------------------|---------|
| `unified_dashboard.py`   | One tabbed HTML dashboard: Poly + Log + RFB Power + Impedance |
| `rfb_plotter_poly.py`    | Per-unit Octiv CSV plots (Power + Impedance vs time) |
| `rfb_log_plotter.py`     | Per-unit generator log plots (Fpow, Rpow, Delta) |
| `dashboard_generators.py`| Shared Plotly layout helpers (cycle-first layout, per-row legends) |

---

## Data-flow diagram

```
Raw source tree  (O:\Operations\...\M5118)
        │
        ▼
consolidate_test_runs.py
        │   scan with rfb_core.scanners.iter_files_fast
        │   copy + rename → {unit}_{source}_run{N}_cycle{M}.{ext}
        ▼
staging/
  {unit}/
    original/            ← original-test files
    {source}_run{N}/     ← debug / retest files
    impedance_scans/     ← impedance scan CSVs
        │
        ├──► rfb_core parsers (load data on demand)
        │       octiv.load_octiv_files()
        │       log_file.load_log_files()
        │       rfb_file.load_rfb_files()
        │       impedance.load_impedance_files()
        │
        ├──► rfb_db.UnitIndex.build_from_staging()
        │       → rfb_unit_index.db  (queryable unit history)
        │
        └──► visualizations scripts
                → interactive HTML dashboards
                → Excel/CSV exports
```

---

## Normalised column names

All parser `load_*` functions produce DataFrames with these columns so
downstream scripts don't need to guess raw column names:

| Domain        | Columns |
|---------------|---------|
| Metadata      | `unit_id`, `run_label`, `cycle` |
| Octiv CSV     | `Frequency_Hz`, `Frequency_MHz`, `Power1_W`, `RealImp_Ohm`, `ImgImp_Ohm`, `sample_idx`, `time_s` |
| Generator log | `gen_time`, `pulse`, `time_ms`, `time_s`, `fpow_w`, `rpow_w`, `delta_w` |
| RFB power     | `time_s`, `Power_W`, `temp_c`, `voltage_v`, `weight_g`, `state` |
| Impedance     | `freq_hz`, `real_ohm`, `imag_ohm`, `abs_ohm` |

---

## Typical workflows

```bash
# 1. Consolidate raw files into staging
python scripts/data_processing/consolidate_test_runs.py

# 2. Build / refresh the unit index
python -c "
from pathlib import Path
from rfb_db.unit_index import UnitIndex
idx = UnitIndex()
n = idx.build_from_staging(Path(r'O:\\...\\M5118\\staging'))
print(idx.summary_df())
"

# 3. Generate visualizations
python scripts/visualizations/unified_dashboard.py
python scripts/visualizations/rfb_plotter_poly.py
python scripts/visualizations/rfb_log_plotter.py

# 4. Stage HRU artifacts
python scripts/data_processing/collect_hru_files.py   # set DRY_RUN=True first

# 5. Run tests
python tests/test_legend_positioning.py
python tests/test_collect_hru_files.py
```

---

## Folder conventions for debug/verification scripts

Standalone debugging and verification scripts (not part of the production
pipeline) belong in the `dev/` directory at the repo root.  Examples:

```
dev/
  check_hru_columns.py
  check_multitests.py
  debug_population.py
  debug_sn.py
  lot_timeline.py
  verify_timeline.py
  ...
```

These may be moved there from the repo root when convenient.  They are not
imported by any production code and can be run directly.

---

## Adding a new data source

1. Add a parser in `scripts/rfb_core/parsers/your_type.py` with a
   `parse_your_type_file(path)` function returning a normalised DataFrame.
2. Add a `find_your_type_files(base)` function in `rfb_core/scanners.py`.
3. Add a new table/column to `rfb_db/unit_index.py` if the source needs to be
   indexed.
4. Wire into `unified_dashboard.py` (new tab) and any relevant
   `data_processing` script.
