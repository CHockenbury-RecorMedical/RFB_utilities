#!/usr/bin/env python3
"""
unified_dashboard.py

Creates a single interactive dashboard with tabs for each plot type:
  1. Poly plots (Power1, RealImp, ImgImp from octiv_py.csv)
  2. Log plots (Fpow, Rpow, Delta from .log files)
  3. RFB Power plots (Power from .rfb files)
  4. Impedance Scan plots (real, imaginary, absolute impedance vs frequency)

Each tab includes:
  - Cycle-first layout (one subplot per cycle; impedance uses single subplot)
  - Unit filter buttons
  - Run filter buttons (impedance: original vs retest scans)
  - All runs overlayed with distinct colors

Usage:
    python unified_dashboard.py
"""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.utils
from plotly.subplots import make_subplots

_HERE = Path(__file__).resolve().parent
_SCRIPTS = _HERE.parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

try:
    from dashboard_generators import (
        create_poly_dashboard,
        create_log_dashboard,
        create_rfb_power_dashboard,
        create_impedance_dashboard,
    )
except ImportError:
    from visualizations.dashboard_generators import (
        create_poly_dashboard,
        create_log_dashboard,
        create_rfb_power_dashboard,
        create_impedance_dashboard,
    )
from rfb_core.parsers.octiv import load_octiv_files
from rfb_core.parsers.log_file import load_log_files
from rfb_core.parsers.rfb_file import load_rfb_files
from rfb_core.parsers.impedance import load_impedance_files

# Input/output directories (same as rfb_plotter_poly.py and rfb_log_plotter.py)
DEFAULT_INPUT_DIR = Path(r"O:\Operations\Christian\NCMR-1044\M5118\staging")
DEFAULT_OUTPUT_SUBDIR = "graphs_unified"
SAMPLE_RATE = 100.0

# ============================================================================
# LOAD LOG DATA
# ============================================================================

def load_log_data(input_dir: Path) -> pd.DataFrame | None:
    """Load generator log data via shared rfb_core parser."""
    print("Loading log data...", flush=True)

    log_files = sorted(p for p in input_dir.rglob("*.log") if p.is_file())
    if not log_files:
        print("  No .log files found")
        return None

    combined = load_log_files(log_files)
    if combined.empty:
        print("  No valid log data found")
        return None

    # Adapt shared-parser schema to dashboard schema
    combined = combined.rename(columns={
        "fpow_w": "Fpow",
        "rpow_w": "Rpow",
        "delta_w": "Delta",
    })
    print(f"  Loaded {len(combined):,} log samples from {len(log_files)} files")
    return combined


# ============================================================================
# LOAD POLY DATA
# ============================================================================

def load_poly_data(input_dir: Path) -> pd.DataFrame | None:
    """Load poly (octiv) data via shared rfb_core parser."""
    print("Loading poly data...", flush=True)

    csv_files = sorted(p for p in input_dir.rglob("*.csv") if p.is_file())
    if not csv_files:
        print("  No poly (Power1/impedance) CSV files found")
        return None

    combined = load_octiv_files(csv_files, sample_rate=SAMPLE_RATE)
    if combined.empty:
        print("  No valid poly data found")
        return None

    # Keep only columns used by downstream dashboard code
    keep = [
        "unit_id", "run_label", "cycle", "sample_idx", "time_s",
        "Power1_W", "RealImp_Ohm", "ImgImp_Ohm",
    ]
    combined = combined[[c for c in keep if c in combined.columns]]
    print(f"  Loaded {len(combined):,} poly samples from {len(csv_files)} files")
    return combined


# ============================================================================
# LOAD RFB POWER DATA
# ============================================================================

def load_rfb_power_data(input_dir: Path) -> pd.DataFrame | None:
    """Load .RFB power data via shared rfb_core parser."""
    print("Loading RFB power data...", flush=True)

    rfb_files = sorted(p for p in input_dir.rglob("*.RFB") if p.is_file())
    if not rfb_files:
        print("  No .RFB files found")
        return None

    combined = load_rfb_files(rfb_files)
    if combined.empty:
        print("  No valid RFB data found")
        return None

    combined = combined.rename(columns={"Power_W": "Power"})
    print(f"  Loaded {len(combined):,} RFB power samples from {len(rfb_files)} files")
    return combined


# ============================================================================
# LOAD IMPEDANCE SCAN DATA
# ============================================================================

def load_impedance_data(input_dir: Path) -> pd.DataFrame | None:
    """Load impedance scan data from staging/{unit}/impedance_scans/ CSVs.
    
    Expected files:
      {unit}_impedance.csv           - original scan
      {unit}_impedance_{suffix}.csv  - retest scans
    
    Each CSV has columns: freq_hz, real_ohm, imag_ohm, abs_ohm
    
    Note: Impedance scans are single measurements per unit (not cycle-based).
    """
    print("Loading impedance scan data...", flush=True)
    
    impedance_files: list[Path] = []
    for imp_dir in [p for p in input_dir.rglob("impedance_scans") if p.is_dir()]:
        unit = imp_dir.parent.name
        impedance_files.extend(sorted(imp_dir.glob(f"{unit}_impedance*.csv")))

    if not impedance_files:
        print("  No impedance_scans folders found")
        return None

    combined = load_impedance_files(impedance_files)
    if combined.empty:
        print("  No valid impedance scan data found")
        return None

    cols = ["freq_hz", "real_ohm", "imag_ohm", "abs_ohm", "unit_id", "run_label"]
    combined = combined[[c for c in cols if c in combined.columns]]
    combined = combined.sort_values(["unit_id", "run_label", "freq_hz"])
    print(f"  Loaded {len(combined):,} impedance samples from {len(impedance_files)} files")
    return combined


# ============================================================================
# ALIGNMENT FUNCTION
# ============================================================================

def align_runs_to_pulse_start(df: pd.DataFrame, power_col: str = "Power1_W", min_power_w: float = 1.0) -> pd.DataFrame:
    """Align runs so pulses start at same time, trim to >= 0."""
    df_aligned = df.copy()
    
    for (unit, cycle), group_indices in df.groupby(["unit_id", "cycle"]).groups.items():
        group = df.loc[group_indices]
        
        # Find earliest pulse start
        ref_time = None
        for run_label in group["run_label"].unique():
            run_data = group[group["run_label"] == run_label].sort_values("time_s")
            power_mask = run_data[power_col] > min_power_w
            if power_mask.any():
                pulse_start_time = run_data.loc[power_mask.idxmax(), "time_s"]
                if ref_time is None or pulse_start_time < ref_time:
                    ref_time = pulse_start_time
        
        if ref_time is None:
            continue
        
        # Shift each run
        for run_label in group["run_label"].unique():
            run_mask = (df_aligned["unit_id"] == unit) & (df_aligned["cycle"] == cycle) & (df_aligned["run_label"] == run_label)
            run_data = df.loc[run_mask].sort_values("time_s")
            power_mask = run_data[power_col] > min_power_w
            
            if power_mask.any():
                pulse_start_time = run_data.loc[power_mask.idxmax(), "time_s"]
                time_shift = pulse_start_time - ref_time
                df_aligned.loc[run_mask, "time_s"] = df_aligned.loc[run_mask, "time_s"] - time_shift
    
    # Trim to >= 0
    df_aligned = df_aligned[df_aligned["time_s"] >= 0.0].reset_index(drop=True)
    return df_aligned


# ============================================================================
# DASHBOARD GENERATION
# ============================================================================

# ============================================================================
# MAIN
# ============================================================================

def generate_tabbed_html(figs: list[tuple[str, go.Figure]]) -> str:
    """Generate a single HTML file with tabs for each dashboard with cross-tab filter persistence."""
    
    # Convert each figure to HTML and extract the plot div
    tabs_html = []
    
    for idx, (plot_name, fig) in enumerate(figs):
        tab_id = plot_name.lower().replace(" ", "_")
        plot_div_id = f"{tab_id}-plot"
        
        # Embed plotly.js in the first figure so the output is fully self-contained
        # for internal/offline hosting. Subsequent figures omit it to avoid duplication.
        include_plotly = True if idx == 0 else False
        fig_html = fig.to_html(include_plotlyjs=include_plotly, div_id=plot_div_id)
        
        # Add data attribute to plot div for tracking
        fig_html_with_attr = fig_html.replace(
            f'id="{plot_div_id}"',
            f'id="{plot_div_id}" data-plot-tab="{tab_id}"'
        )
        
        # Create tab with custom filter controls + plot
        tabs_html.append(
            f'    <div id="{tab_id}-tab" class="tab-content" data-tab-name="{plot_name}">\n'
            f'      <div class="plot-filters" data-target="{plot_div_id}">\n'
            f'        <div class="filter-row filter-units"></div>\n'
            f'        <div class="filter-row filter-runs"></div>\n'
            f'      </div>\n'
            f'{fig_html_with_attr}\n'
            f'    </div>'
        )
    
    tabs_content = "\n".join(tabs_html)
    
    # Create tab buttons
    tab_buttons = []
    for plot_name, _ in figs:
        tab_id = plot_name.lower().replace(" ", "_")
        tab_buttons.append(f'<button class="tab-button" onclick="switchTab(\'{tab_id}-tab\')">{plot_name}</button>')
    
    tabs_buttons_html = "\n            ".join(tab_buttons)
    
    # Build HTML with inline JavaScript (no f-string complications)
    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Unified RFB Analysis Dashboard</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        html, body { width: 100%; height: 100%; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #f5f5f5; }
        .container { display: flex; flex-direction: column; width: 100%; height: 100vh; }
        .header { background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,0.1); flex-shrink: 0; }
        .header h1 { font-size: 28px; margin-bottom: 5px; }
        .header p { font-size: 14px; opacity: 0.9; }
        .tabs-container { background: white; border-bottom: 2px solid #ddd; padding: 0; display: flex; gap: 0; box-shadow: 0 1px 3px rgba(0,0,0,0.1); flex-shrink: 0; overflow-x: auto; }
        .tab-button { flex: 0 0 auto; padding: 15px 25px; border: none; background: white; cursor: pointer; font-size: 16px; font-weight: 500; color: #333; border-bottom: 3px solid transparent; transition: all 0.3s ease; text-transform: uppercase; letter-spacing: 0.5px; white-space: nowrap; }
        .tab-button:hover { background: #f9f9f9; color: #667eea; }
        .tab-button.active { color: #667eea; border-bottom-color: #667eea; background: #f0f4ff; }
        .content { flex: 1; overflow: auto; background: white; padding-top: 30px; }
        .tab-content { display: none; width: 100%; padding: 0 20px 20px 20px; }
        .tab-content.active { display: block; }
        .plot-filters {
            position: sticky;
            top: 0;
            z-index: 25;
            margin: 2px 0 6px 0;
            padding: 4px 6px 2px 6px;
            background: rgba(255, 255, 255, 0.96);
            border-bottom: 1px solid #e5e7eb;
        }
        .filter-row { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 4px; }
        .filter-row:last-child { margin-bottom: 0; }
        .filter-btn {
            border: 1px solid #9aa6b2;
            background: #f8fafc;
            color: #1f2937;
            padding: 3px 8px;
            font-size: 11px;
            border-radius: 4px;
            cursor: pointer;
        }
        .filter-btn.active {
            background: #2563eb;
            border-color: #1d4ed8;
            color: #ffffff;
        }
        .info-bar { background: #e8f4f8; padding: 10px 20px; font-size: 13px; color: #555; border-top: 1px solid #ddd; flex-shrink: 0; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Unified RFB Analysis Dashboard</h1>
            <p>Click tabs to switch between Poly, Log, RFB Power, and Impedance visualizations</p>
        </div>
        
        <div class="tabs-container">
            """ + tabs_buttons_html + """
        </div>
        
        <div class="content">
            """ + tabs_content + """
        </div>
        
        <div class="info-bar">
            Tip: Unit and Run rows are independent toggles and are applied together
        </div>
    </div>
    
    <script>
        const filterStateByPlot = {};

        function parseTraceMeta(traceName) {
            if (!traceName) return { run: null, unit: null };
            const parts = String(traceName).split('|').map(s => s.trim());
            if (parts.length >= 2) return { run: parts[0], unit: parts[1] };
            return { run: parts[0], unit: null };
        }

        function applyPlotFilters(plotId) {
            const gd = document.getElementById(plotId);
            if (!gd || !gd.data) return;
            const state = filterStateByPlot[plotId] || { unit: 'ALL', run: 'ALL' };
            const visible = gd.data.map(tr => {
                const meta = parseTraceMeta(tr.name);
                const unitOk = state.unit === 'ALL' || meta.unit === state.unit;
                const runOk = state.run === 'ALL' || meta.run === state.run;
                return unitOk && runOk;
            });
            Plotly.restyle(gd, { visible: visible });
        }

        function setActiveButton(rowEl, selectedLabel) {
            rowEl.querySelectorAll('.filter-btn').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.label === selectedLabel);
            });
        }

        function buildFilterControlsForPlot(container) {
            const plotId = container.dataset.target;
            const gd = document.getElementById(plotId);
            if (!gd || !gd.data) return false;

            const units = [];
            const runs = [];
            gd.data.forEach(tr => {
                const meta = parseTraceMeta(tr.name);
                if (meta.unit && !units.includes(meta.unit)) units.push(meta.unit);
                if (meta.run && !runs.includes(meta.run)) runs.push(meta.run);
            });

            if (!filterStateByPlot[plotId]) {
                filterStateByPlot[plotId] = { unit: 'ALL', run: 'ALL' };
            }

            const unitRow = container.querySelector('.filter-units');
            const runRow = container.querySelector('.filter-runs');
            unitRow.innerHTML = '';
            runRow.innerHTML = '';

            const makeBtn = (label, onClick) => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'filter-btn';
                btn.dataset.label = label;
                btn.textContent = label;
                btn.addEventListener('click', onClick);
                return btn;
            };

            unitRow.appendChild(makeBtn('All units', () => {
                filterStateByPlot[plotId].unit = 'ALL';
                setActiveButton(unitRow, 'All units');
                applyPlotFilters(plotId);
            }));
            units.forEach(unit => {
                unitRow.appendChild(makeBtn(unit, () => {
                    filterStateByPlot[plotId].unit = unit;
                    setActiveButton(unitRow, unit);
                    applyPlotFilters(plotId);
                }));
            });

            runRow.appendChild(makeBtn('All runs', () => {
                filterStateByPlot[plotId].run = 'ALL';
                setActiveButton(runRow, 'All runs');
                applyPlotFilters(plotId);
            }));
            runs.forEach(run => {
                runRow.appendChild(makeBtn(run, () => {
                    filterStateByPlot[plotId].run = run;
                    setActiveButton(runRow, run);
                    applyPlotFilters(plotId);
                }));
            });

            const initialUnit = filterStateByPlot[plotId].unit === 'ALL' ? 'All units' : filterStateByPlot[plotId].unit;
            const initialRun = filterStateByPlot[plotId].run === 'ALL' ? 'All runs' : filterStateByPlot[plotId].run;
            setActiveButton(unitRow, initialUnit);
            setActiveButton(runRow, initialRun);
            applyPlotFilters(plotId);
            return true;
        }

        function initializeAllFilterControls(retries = 0) {
            const containers = Array.from(document.querySelectorAll('.plot-filters'));
            let allReady = true;
            containers.forEach(c => {
                const ok = buildFilterControlsForPlot(c);
                if (!ok) allReady = false;
            });
            if (!allReady && retries < 20) {
                setTimeout(() => initializeAllFilterControls(retries + 1), 150);
            }
        }

        function switchTab(tabId) {
            document.querySelectorAll('.tab-content').forEach(tab => tab.classList.remove('active'));
            document.querySelectorAll('.tab-button').forEach(btn => btn.classList.remove('active'));

            const selectedTab = document.getElementById(tabId);
            if (selectedTab) selectedTab.classList.add('active');
            if (event && event.target) event.target.classList.add('active');

            setTimeout(() => {
                window.dispatchEvent(new Event('resize'));
            }, 100);
        }

        window.addEventListener('load', () => {
            const firstButton = document.querySelector('.tab-button');
            if (firstButton) firstButton.click();
            setTimeout(() => {
                window.dispatchEvent(new Event('resize'));
                initializeAllFilterControls();
            }, 250);
        });
    </script>
</body>
</html>
"""
    
    return html_content




def main() -> None:
    """Generate unified dashboard with tabs for each plot type."""
    input_dir = DEFAULT_INPUT_DIR if DEFAULT_INPUT_DIR.exists() else Path(".")
    if not input_dir.exists():
        raise SystemExit(f"Input dir does not exist: {input_dir}")
    
    print("\n" + "=" * 72)
    print("UNIFIED DASHBOARD GENERATOR")
    print("=" * 72)
    print(f"Input directory: {input_dir.resolve()}\n")
    
    # Load all data types
    log_df = load_log_data(input_dir)
    poly_df = load_poly_data(input_dir)
    rfb_df = load_rfb_power_data(input_dir)
    impedance_df = load_impedance_data(input_dir)
    
    print()
    
    # Align data
    if log_df is not None:
        log_df = align_runs_to_pulse_start(log_df, "Fpow", 1.0)
    if poly_df is not None:
        poly_df = align_runs_to_pulse_start(poly_df, "Power1_W", 1.0)
    if rfb_df is not None:
        rfb_df = align_runs_to_pulse_start(rfb_df, "Power", 1.0)
    # Note: impedance data doesn't need alignment (frequency-ordered, single measurement)
    
    # Create dashboards using shared generators
    figs = []
    if poly_df is not None:
        fig_poly = create_poly_dashboard(poly_df)
        figs.append(("Poly", fig_poly))
    
    if log_df is not None:
        fig_log = create_log_dashboard(log_df)
        figs.append(("Log", fig_log))
    
    if rfb_df is not None:
        fig_rfb = create_rfb_power_dashboard(rfb_df)
        figs.append(("RFB Power", fig_rfb))
    
    if impedance_df is not None:
        fig_impedance = create_impedance_dashboard(impedance_df)
        figs.append(("Impedance", fig_impedance))
    
    if not figs:
        print("No data loaded!")
        return
    
    # Save combined tabbed dashboard
    print("Creating unified tabbed dashboard...", flush=True)
    print(f"  Figures to include: {len(figs)}", flush=True)
    for name, _ in figs:
        print(f"    - {name}", flush=True)
    
    plot_dir = input_dir / DEFAULT_OUTPUT_SUBDIR
    plot_dir.mkdir(parents=True, exist_ok=True)
    out_path = plot_dir / "unified_dashboard.html"
    
    # Generate HTML with tabs
    html_content = generate_tabbed_html(figs)
    
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    
    print(f"  HTML file size: {len(html_content) / 1024 / 1024:.2f} MB", flush=True)
    print(f"\n✓ Unified dashboard saved to: {out_path}\n")
    print("=" * 72)


if __name__ == "__main__":
    main()
