# RFB Utilities — Copilot Instructions

## Big picture
- This repo is a notebook-first RFB analysis workspace plus production-style Python scripts under `scripts/`.
- Primary pipeline: **raw RFB/CSV/LOG files → consolidated staging files → Plotly dashboards + Excel/CSV outputs**.
- A secondary standalone utility exists: `scripts/data_processing/collect_hru_files.py` for HRU transducer artifact collection (`xdcr_*.pdf/.mat`) and manifest reporting.

## Codebase map (read these first)
- `scripts/data_processing/consolidate_test_runs.py`: canonical file consolidation/renaming into staging (`{unit}_{source}_run{N}_cycle{M}...`).
- `scripts/visualizations/dashboard_generators.py`: single source of truth for cycle-first dashboard layout/legend behavior.
- `scripts/visualizations/unified_dashboard.py`: loads poly/log/RFB data and emits one tabbed HTML dashboard.
- `scripts/visualizations/rfb_plotter_poly.py` and `rfb_log_plotter.py`: detailed per-modality plotting and exports.
- `scripts/utilities/rfb_plotter.py`: reusable extraction/plot utilities used by notebooks.
- Notebooks: `RFB_raw_plot_v3.ipynb`, `RFB_read_avg.ipynb`, `summary_data_fit.ipynb` show parsing/fitting conventions.

## Project-specific conventions to preserve
- Most scripts are **constant-driven** (no CLI parser): update top-level constants like `DEFAULT_INPUT_DIR`, `BASE_PATH`, `STAGING_DIR`, `COPY_MODE`, `DRY_RUN`.
- Keep normalized analysis columns stable: `unit_id`, `cycle`, `run_label`, `time_s`, and metric names like `Power1_W`, `RealImp_Ohm`, `ImgImp_Ohm`.
- Consolidation semantics matter: each distinct parent folder is treated as a run and ordered by earliest file mtime.
- `consolidate_test_runs.py` intentionally wipes/rebuilds staging each run; do not change this lightly.
- Dashboard behavior (per-row legends, dynamic figure height, cycle-first layout) is centralized in `dashboard_generators.py`; extend there, not per-script.
- For notebook edits, preserve existing variable names and expected columns (`Ht`, `Power`, `SN`, `target`) used by downstream cells.

## Data/file patterns
- Raw RFB files are parsed from `[Raw Data]` tab-separated sections; common columns include `Time`, `Temperature`, `Voltage`, `Weight`, `Power`, `State`.
- Consolidated filenames are regex-parsed across scripts; avoid changing naming format unless all parsers are updated.
- `collect_hru_files.py` relies on regex pattern `xdcr_D{lot}_{sn6}_{DDMonYYYYHHMMSS}[_{extra}].(pdf|mat)` and writes `manifest.csv` + `summary_by_sn.csv`.

## External dependencies and environment assumptions
- Core: `pandas`, `numpy`, `plotly`; optional: `scipy` (MAT export), `pywin32` (owner/SID logic in `prod_RFB_data_mining.py`).
- Paths are often hardcoded to Windows network shares (`O:\...`); for local testing, point constants to local folders.
- This repo is Windows-oriented (PowerShell commands and Win32 ownership checks).

## Practical workflows
- Consolidate runs: `python scripts/data_processing/consolidate_test_runs.py`
- Generate unified dashboard: `python scripts/visualizations/unified_dashboard.py`
- Poly-only/log-only plots: `python scripts/visualizations/rfb_plotter_poly.py` and `python scripts/visualizations/rfb_log_plotter.py`
- HRU collection run: `python scripts/data_processing/collect_hru_files.py` (use `DRY_RUN = True` first).
- Validation check for legend placement: `python tests/test_legend_positioning.py`

## Known gotcha
- `consolidate_test_runs.py` reads config from `scripts/data_processing/consolidate_config.json`; a root-level `consolidate_config.json` will not be read unless copied/relocated.


# Copilot Instructions for NCMR-1026

## Project scope and architecture
- This repo is a **single-script data collection utility** centered on `collect_hru_files.py`.
- Purpose: scan a large HRU source tree, find transducer artifacts (`xdcr_*.pdf` / `xdcr_*.mat`), copy them into a local working tree, and emit two CSV reports.
- Main flow in `main()`:
  1) recursively enumerate files (`iter_files_fast`)  
  2) filter by extension and filename regex (`PATTERN`)  
  3) parse metadata (`lot`, `sn`, `dt`)  
  4) copy with collision-safe naming (`make_unique_dest`)  
  5) write `manifest.csv` and `summary_by_sn.csv`.

## Critical code patterns (project-specific)
- Configuration is constant-driven (no CLI parser). Edit top-level constants (`SRC_ROOT`, `DST_ROOT`, `COPY_MODE`, `DRY_RUN`, etc.) rather than adding ad-hoc globals.
- Filename parsing is authoritative via `PATTERN` and expects:
  - prefix: `xdcr_D...`
  - 6-digit SN
  - datetime token format: `DDMonYYYYHHMMSS` (e.g., `05Jun2024113639`)
  - optional extra suffix before extension.
- Case-insensitive matching is intentional for both filename prefix and extension.
- Duplicate destination names must not overwrite; preserve `make_unique_dest()` behavior (`_copyN`).
- Lightweight dedupe signal uses `sha256_first_1mb()` (first 1 MB only) for performance on large datasets.
- Traversal uses `os.scandir` stack iteration (`iter_files_fast`) for speed and resilience to directory permission issues.

## Data outputs and contracts
- Output files are written under `DST_ROOT`:
  - `manifest.csv`: one row per matched file with parse/copy status and errors.
  - `summary_by_sn.csv`: SN-level file-count summary sorted by count desc.
- `MatchRecord` defines the manifest schema; keep CSV headers and field ordering aligned with dataclass fields when changing schema.
- `sn` is treated as a string to preserve leading zeros.

## Developer workflow
- There is no formal build system or test suite in this repo today.
- Typical validation loop:
  1) set constants at top of script (especially `SRC_ROOT`, `DST_ROOT`, `DRY_RUN`)  
  2) run `python collect_hru_files.py`  
  3) inspect generated CSVs under destination root.
- Use `DRY_RUN = True` for safe iteration when adjusting parsing/copy logic.
- Use `MAX_MATCHED_FILES` to cap run size for quick checks during development.

## Integration points and assumptions
- External dependency is the source filesystem tree at `SRC_ROOT`; expect inaccessible files/folders and keep exception-tolerant behavior.
- Optional include filter (`INCLUDE_SN_FILE`) extracts all 6-digit tokens from text/CSV-like files via regex.
- `COPY_MODE` controls destination partitioning (`flat`, `by_lot`, `by_sn`); default behavior is `by_sn`.

## Change guidance for AI agents
- Prefer minimal, surgical edits in `collect_hru_files.py`; this repo is intentionally lightweight.
- Do not introduce heavyweight frameworks unless explicitly requested.
- Preserve backward-compatible CSV columns unless a migration is requested.
- If extending functionality, keep fast-scan and partial-failure-tolerant behavior intact.
