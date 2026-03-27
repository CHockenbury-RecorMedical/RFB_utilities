#!/usr/bin/env python3
"""
rfb_plotter_poly.py

Consolidated plotting and analysis tool for RFB test data organized by
consolidate_test_runs.py. Scans the staging directory for octiv_py.csv files
(one per unit/run/cycle combination) and generates:
    1. Individual interactive HTML plots (Power + Impedance vs Time) per cycle
    2. Multi-cycle comparison plots showing all cycles of a run together
    3. Optional MATLAB .mat export with auto-generated plotting script

Data Source:
    * Input: octiv_py.csv files from staging folder (created by consolidate_test_runs.py)
    * These CSVs contain Power1, Real Impedance, and Imaginary Impedance columns
    * Naming convention: {unit}_{source}_run{N}_cycle{M}_octiv_py.csv

Organization:
    * All MATLAB-related code is in generate_matlab_export()
    * Individual plots: generate_individual_plots()
    * Multi-cycle comparison: generate_comparison_plots()
    * Toggle features by commenting out function calls in main()

Usage:
    python rfb_plotter_poly.py
    (reads from DEFAULT_INPUT_DIR or current directory)
"""

import re
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd

# optional MATLAB export; requires scipy.io
try:
    from scipy.io import savemat
except ImportError:
    savemat = None

savemat = None # disable MATLAB export by default; set to savemat if you want it

# fallback input directory used when no --input-dir argument is supplied
# Points to the staging folder where consolidate_test_runs.py outputs renamed files
DEFAULT_INPUT_DIR = Path(r'O:\Operations\Christian\NCMR-1044\M5118\staging')

# sampling frequency in Hz (0.01s between samples -> 100 Hz)
SAMPLE_RATE = 100.0

# plotting dependencies for graphing summarized results
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# example /data directory (unused by main script) - use raw string to avoid \N escape
path = r'O:\Operations\Christian\NCMR-1044\M5118'

# Match filenames like:
#   043110_1_octiv_py.csv
#   039466A_2_octiv_py.csv
#   someUnit-3-octiv.csv  (dash supported too)
OCTIV_NAME_RE = re.compile(
    r"^(?P<unit>.+?)[_-](?P<cycle>\d+).*octiv.*\.csv$",
    re.IGNORECASE
)

# For consolidated filenames like: 043111_run2_original_cycle1_octiv_py.csv
# Extract: unit, run_number, test_source, cycle
CONSOLIDATED_NAME_RE = re.compile(
    r"^(?P<unit>.+?)_run(?P<runnum>\d+)_(?P<source>\w+)_cycle(?P<cycle>\d+).*octiv.*\.csv$",
    re.IGNORECASE
)


# Column candidates (handles small naming differences)
COL_CANDIDATES = {
    "freq": ["Frequency", "Freq", "frequency"],
    "power": ["Power1", "Power 1", "Power_1"],
    "real": ["Real Imp 1", "Real_Imp_1", "RealImp1", "Real Impedance 1"],
    "imag": ["Img Imp 1", "Img_Imp_1", "Imag Imp 1", "Imag_Imp_1", "ImgImp1"],
}


def infer_unit_cycle(filename: str):
    # Try new consolidated format first (unit_run_source_cycle)
    m = CONSOLIDATED_NAME_RE.match(filename)
    if m:
        return m.group("unit"), int(m.group("cycle"))
    # Fall back to old format (unit_cycle)
    m = OCTIV_NAME_RE.match(filename)
    if not m:
        return None, None
    return m.group("unit"), int(m.group("cycle"))


def parse_run_metadata(filename: str):
    """Try to extract (unit, run_number, test_source, cycle) from consolidated filename.
    
    Returns tuple (unit, run_number, test_source, cycle) or (None, None, None, None) if not consolidated format.
    """
    m = CONSOLIDATED_NAME_RE.match(filename)
    if m:
        return m.group("unit"), int(m.group("runnum")), m.group("source"), int(m.group("cycle"))
    return None, None, None, None


def pick_col(df: pd.DataFrame, candidates):
    cols = set(df.columns)
    for c in candidates:
        if c in cols:
            return c
    return None


def looks_like_octiv_with_targets(path: Path) -> bool:
    """Fast check: read just header row and see if it has needed columns."""
    try:
        df0 = pd.read_csv(path, nrows=0, engine="python")
    except Exception:
        return False

    # Drop unnamed/index col if present in header
    cols = list(df0.columns)
    if cols and (str(cols[0]).startswith("Unnamed") or str(cols[0]).strip() == ""):
        cols = cols[1:]
    cols = [str(c).strip() for c in cols]
    cols_set = set(cols)

    need = set(COL_CANDIDATES["power"]) & cols_set and \
           set(COL_CANDIDATES["real"]) & cols_set and \
           set(COL_CANDIDATES["imag"]) & cols_set and \
           set(COL_CANDIDATES["freq"]) & cols_set
    return bool(need)


def load_octiv_targets(path: Path) -> pd.DataFrame | None:
    """Load Octiv CSV and return a normalized dataframe with only the target columns."""
    try:
        df = pd.read_csv(path, engine="python")
    except Exception:
        return None

    # Drop unnamed/index first column if present
    if df.columns.size and (str(df.columns[0]).startswith("Unnamed") or str(df.columns[0]).strip() == ""):
        df = df.drop(columns=[df.columns[0]])

    df.columns = [str(c).strip() for c in df.columns]

    freq_col = pick_col(df, COL_CANDIDATES["freq"])
    pwr_col  = pick_col(df, COL_CANDIDATES["power"])
    real_col = pick_col(df, COL_CANDIDATES["real"])
    imag_col = pick_col(df, COL_CANDIDATES["imag"])

    if not (freq_col and pwr_col and real_col and imag_col):
        return None

    # Convert to numeric
    freq = pd.to_numeric(df[freq_col], errors="coerce")
    pwr  = pd.to_numeric(df[pwr_col], errors="coerce")
    real = pd.to_numeric(df[real_col], errors="coerce")
    imag = pd.to_numeric(df[imag_col], errors="coerce")

    # earlier versions trimmed rows where all four values were zero
    # (these were padding from Octiv).  The user requested retaining every
    # raw sample, so we no longer drop any rows here.

    # Frequency MHz helper: if values are ~8,900,000 treat as Hz
    if freq.dropna().empty:
        freq_mhz = freq
    else:
        freq_mhz = freq / 1e6 if freq.dropna().median() > 1e5 else freq

    out = pd.DataFrame({
        "Frequency_Hz": freq.values,
        "Frequency_MHz": freq_mhz.values,
        "Power1_W": pwr.values,
        "RealImp_Ohm": real.values,
        "ImgImp_Ohm": imag.values,
    })
    return out



# =============================================================================
# PLOTTING FUNCTIONS
# =============================================================================

def generate_individual_plots(df: pd.DataFrame, out_dir: Path):
    """Generate individual HTML plots for each unit/run/cycle combination.
    
    Creates one interactive Plotly HTML file per cycle showing:
        - Power (W) on primary y-axis
        - Real and Imaginary Impedance (Ω) on secondary y-axis
        
    Files are organized in subfolders by unit: out_dir/{unit}/{unit}_{run}_cycle{N}_metrics.html
    
    Args:
        df: Combined DataFrame with columns [unit_id, cycle, run_label, time_s, Power1_W, RealImp_Ohm, ImgImp_Ohm]
        out_dir: Base directory for plot output
    """
    print("=" * 72)
    print("GENERATING INDIVIDUAL CYCLE PLOTS")
    print("=" * 72)
    
    for unit in sorted(df["unit_id"].unique()):
        sub = df[df["unit_id"] == unit]
        if sub.empty:
            continue
            
        print(f"Plotting unit {unit}...", flush=True)
        
        for (cycle, run_label), cycle_run_df in sub.groupby(["cycle", "run_label"]):
            print(f"  cycle {cycle} ({run_label})...", flush=True)
            cycle_run_df = cycle_run_df.sort_values("sample_idx")
            xvals = cycle_run_df["time_s"]
            
            fig = make_subplots(specs=[[{"secondary_y": True}]])
            fig.add_trace(
                go.Scatter(
                    x=xvals,
                    y=cycle_run_df["Power1_W"],
                    mode="lines+markers",
                    name="Power1 (W)",
                    marker=dict(size=4),
                ),
                secondary_y=False,
            )
            fig.add_trace(
                go.Scatter(
                    x=xvals,
                    y=cycle_run_df["RealImp_Ohm"],
                    mode="lines+markers",
                    name="Real Impedance (Ω)",
                    marker=dict(size=4),
                ),
                secondary_y=True,
            )
            fig.add_trace(
                go.Scatter(
                    x=xvals,
                    y=cycle_run_df["ImgImp_Ohm"],
                    mode="lines+markers",
                    name="Imag Impedance (Ω)",
                    marker=dict(size=4),
                ),
                secondary_y=True,
            )

            fig.update_layout(
                title=f"Unit {unit} - {run_label} - Cycle {cycle}",
                xaxis_title="Time (s)",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                template="plotly_white",
                margin=dict(l=50, r=50, t=50, b=50),
            )
            fig.update_yaxes(title_text="Power (W)", secondary_y=False)
            fig.update_yaxes(title_text="Impedance (Ω)", secondary_y=True)

            # ensure per-unit graph folder
            unit_graph_dir = out_dir / unit
            unit_graph_dir.mkdir(parents=True, exist_ok=True)
            out_file = unit_graph_dir / f"{unit}_{run_label}_cycle{cycle}_metrics.html"
            fig.write_html(out_file)
    
    print(f"Individual plots written to: {out_dir.resolve()}")


def generate_comparison_plots(df: pd.DataFrame, out_dir: Path):
    """Generate multi-cycle comparison plots for each unit/run combination.
    
    Creates one HTML file per run showing all cycles overlaid on the same axes.
    This makes it easy to compare cycle-to-cycle performance within a single test run.
    
    Layout: 3 vertically stacked subplots with shared x-axis:
        - Top: Power (W) for all cycles
        - Middle: Real Impedance (Ω) for all cycles
        - Bottom: Imaginary Impedance (Ω) for all cycles
    
    Files saved as: out_dir/{unit}/{unit}_{run}_all_cycles_comparison.html
    
    Args:
        df: Combined DataFrame with columns [unit_id, cycle, run_label, time_s, Power1_W, RealImp_Ohm, ImgImp_Ohm]
        out_dir: Base directory for plot output
    """
    print("=" * 72)
    print("GENERATING MULTI-CYCLE COMPARISON PLOTS")
    print("=" * 72)
    
    for unit in sorted(df["unit_id"].unique()):
        unit_df = df[df["unit_id"] == unit]
        if unit_df.empty:
            continue
            
        print(f"Creating comparison plots for unit {unit}...", flush=True)
        
        # Group by run_label to create one comparison plot per run
        for run_label, run_df in unit_df.groupby("run_label"):
            cycles = sorted(run_df["cycle"].unique())
            if len(cycles) < 2:
                print(f"  {run_label}: only 1 cycle, skipping comparison plot", flush=True)
                continue
                
            print(f"  {run_label}: comparing {len(cycles)} cycles...", flush=True)
            
            # Create 3-row subplot: Power, Real Imp, Imag Imp
            fig = make_subplots(
                rows=3, cols=1,
                shared_xaxes=True,
                subplot_titles=("Power (W)", "Real Impedance (Ω)", "Imaginary Impedance (Ω)"),
                vertical_spacing=0.08,
            )
            
            colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd', '#8c564b', '#e377c2', '#7f7f7f']
            
            for i, cycle in enumerate(cycles):
                cycle_df = run_df[run_df["cycle"] == cycle].sort_values("sample_idx")
                xvals = cycle_df["time_s"]
                color = colors[i % len(colors)]
                
                # Power subplot (row 1)
                fig.add_trace(
                    go.Scatter(
                        x=xvals,
                        y=cycle_df["Power1_W"],
                        mode="lines",
                        name=f"Cycle {cycle}",
                        line=dict(color=color),
                        legendgroup=f"cycle{cycle}",
                        showlegend=True,
                    ),
                    row=1, col=1
                )
                
                # Real Impedance subplot (row 2)
                fig.add_trace(
                    go.Scatter(
                        x=xvals,
                        y=cycle_df["RealImp_Ohm"],
                        mode="lines",
                        name=f"Cycle {cycle}",
                        line=dict(color=color),
                        legendgroup=f"cycle{cycle}",
                        showlegend=False,
                    ),
                    row=2, col=1
                )
                
                # Imaginary Impedance subplot (row 3)
                fig.add_trace(
                    go.Scatter(
                        x=xvals,
                        y=cycle_df["ImgImp_Ohm"],
                        mode="lines",
                        name=f"Cycle {cycle}",
                        line=dict(color=color),
                        legendgroup=f"cycle{cycle}",
                        showlegend=False,
                    ),
                    row=3, col=1
                )
            
            fig.update_xaxes(title_text="Time (s)", row=3, col=1)
            fig.update_yaxes(title_text="Power (W)", row=1, col=1)
            fig.update_yaxes(title_text="Real Imp (Ω)", row=2, col=1)
            fig.update_yaxes(title_text="Imag Imp (Ω)", row=3, col=1)
            
            fig.update_layout(
                title=f"Unit {unit} - {run_label} - All Cycles Comparison",
                height=900,
                template="plotly_white",
                legend=dict(orientation="v", yanchor="top", y=1, xanchor="left", x=1.02),
            )
            
            # Save to unit subfolder
            unit_graph_dir = out_dir / unit
            unit_graph_dir.mkdir(parents=True, exist_ok=True)
            out_file = unit_graph_dir / f"{unit}_{run_label}_all_cycles_comparison.html"
            fig.write_html(out_file)
    
    print(f"Comparison plots written to: {out_dir.resolve()}")


# =============================================================================
# MATLAB EXPORT FUNCTIONS
# =============================================================================

def generate_matlab_export(df: pd.DataFrame, input_dir: Path, timestamp: str):
    """Generate MATLAB .mat file and plotting script.
    
    Exports the combined DataFrame to a .mat file with all columns as arrays.
    Also creates a MATLAB script that loops through units/cycles and generates
    comparison plots.
    
    Args:
        df: Combined DataFrame to export
        input_dir: Input directory (parent of matlab/ output folder)
        timestamp: Timestamp string for unique filenames
        
    Returns:
        True if export succeeded, False otherwise
    """
    if savemat is None:
        print("Skipping MATLAB export: scipy not installed or disabled.")
        return False
    
    print("=" * 72)
    print("GENERATING MATLAB EXPORT")
    print("=" * 72)
    
    matlab_dir = input_dir / "matlab"
    matlab_dir.mkdir(parents=True, exist_ok=True)
    mat_filename = f"combined_{timestamp}.mat"
    mat_path = matlab_dir / mat_filename
    
    try:
        # Convert DataFrame to dict of arrays
        mat_dict = {col: df[col].values for col in df.columns}
        savemat(mat_path, mat_dict)
        print(f"MAT file written to: {mat_path.resolve()}")
    except Exception as e:
        print(f"Warning: MATLAB export failed ({e})")
        return False
    
    # Create MATLAB plotting script
    mscript = mat_path.with_suffix('.m')
    with open(mscript, 'w') as f:
        f.write("%% Auto-generated MATLAB script for RFB test data visualization\n")
        f.write("%% Generates comparison plots: all cycles per run on same axes\n\n")
        f.write(f"data = load('{mat_filename}');\n")
        f.write("%% data contains: unit_id, cycle, run_label, sample_idx, time_s, \n")
        f.write("%%                Power1_W, RealImp_Ohm, ImgImp_Ohm, source_file\n\n")
        
        f.write("units = unique(data.unit_id);\n")
        f.write("for ui = 1:numel(units)\n")
        f.write("    u = units{ui};\n")
        f.write("    mask_u = strcmp(data.unit_id, u);\n")
        f.write("    runs = unique(data.run_label(mask_u));\n\n")
        
        f.write("    for ri = 1:numel(runs)\n")
        f.write("        r = runs{ri};\n")
        f.write("        mask_r = mask_u & strcmp(data.run_label, r);\n")
        f.write("        cycles = unique(data.cycle(mask_r));\n\n")
        
        f.write("        %% Create figure with 3 subplots for this run\n")
        f.write("        figure('Name', sprintf('%s - %s', u, r));\n\n")
        
        f.write("        %% Power subplot\n")
        f.write("        subplot(3,1,1);\n")
        f.write("        hold on;\n")
        f.write("        for ci = 1:numel(cycles)\n")
        f.write("            c = cycles(ci);\n")
        f.write("            mask = mask_r & (data.cycle == c);\n")
        f.write("            plot(data.time_s(mask), data.Power1_W(mask), 'DisplayName', sprintf('Cycle %d', c));\n")
        f.write("        end\n")
        f.write("        xlabel('Time (s)');\n")
        f.write("        ylabel('Power (W)');\n")
        f.write("        legend('show');\n")
        f.write("        title(sprintf('%s - %s - Power', u, r));\n")
        f.write("        grid on;\n")
        f.write("        hold off;\n\n")
        
        f.write("        %% Real Impedance subplot\n")
        f.write("        subplot(3,1,2);\n")
        f.write("        hold on;\n")
        f.write("        for ci = 1:numel(cycles)\n")
        f.write("            c = cycles(ci);\n")
        f.write("            mask = mask_r & (data.cycle == c);\n")
        f.write("            plot(data.time_s(mask), data.RealImp_Ohm(mask), 'DisplayName', sprintf('Cycle %d', c));\n")
        f.write("        end\n")
        f.write("        xlabel('Time (s)');\n")
        f.write("        ylabel('Real Impedance (Ω)');\n")
        f.write("        legend('show');\n")
        f.write("        title('Real Impedance');\n")
        f.write("        grid on;\n")
        f.write("        hold off;\n\n")
        
        f.write("        %% Imaginary Impedance subplot\n")
        f.write("        subplot(3,1,3);\n")
        f.write("        hold on;\n")
        f.write("        for ci = 1:numel(cycles)\n")
        f.write("            c = cycles(ci);\n")
        f.write("            mask = mask_r & (data.cycle == c);\n")
        f.write("            plot(data.time_s(mask), data.ImgImp_Ohm(mask), 'DisplayName', sprintf('Cycle %d', c));\n")
        f.write("        end\n")
        f.write("        xlabel('Time (s)');\n")
        f.write("        ylabel('Imaginary Impedance (Ω)');\n")
        f.write("        legend('show');\n")
        f.write("        title('Imaginary Impedance');\n")
        f.write("        grid on;\n")
        f.write("        hold off;\n")
        f.write("    end\n")
        f.write("end\n")
    
    print(f"MATLAB script written to: {mscript.resolve()}")
    print(f"To run in MATLAB: cd('{matlab_dir}'), then run {mscript.name}")
    return True


# =============================================================================
# DATA SCANNING AND LOADING
# =============================================================================

def report_column_locations(input_dir: Path):
    """Scan directory and report which file types contain target columns.
    
    Reports counts of octiv CSV files vs other CSV files that contain
    the required Power1, Real Imp, and Imag Imp columns.
    
    Args:
        input_dir: Directory to scan recursively
    """
    print("=" * 72)
    print("COLUMN LOCATION REPORT")
    print("Scanning for Power1 + Real Imp 1 + Img Imp 1...")
    
    hits = {"octiv_csv": 0, "other_csv": 0}
    for p in input_dir.rglob("*.csv"):
        if looks_like_octiv_with_targets(p) and "octiv" in p.name.lower():
            hits["octiv_csv"] += 1
        elif looks_like_octiv_with_targets(p):
            hits["other_csv"] += 1

    print(f"  '*octiv*.csv' files: {hits['octiv_csv']}")
    print(f"  other .csv files:   {hits['other_csv']}")
    print("NOTE: Generator '.log' files use a different table and won't have these columns.")
    print("=" * 72)


def scan_and_load_data(input_dir: Path) -> pd.DataFrame:
    """Scan input directory and load all octiv_py.csv files into a combined DataFrame.
    
    Searches recursively for CSV files matching the octiv naming pattern and loads
    Power/Impedance data from each. Automatically detects consolidated run format
    (unit_source_runN_cycleM) or fallback format (unit_cycle).
    
    Args:
        input_dir: Directory to scan (typically staging folder from consolidate_test_runs.py)
        
    Returns:
        Combined DataFrame with columns:
            - unit_id: Unit serial number
            - cycle: Cycle number within run
            - run_label: Run identifier (e.g., "debug_run1", "original")
            - sample_idx: Sample index within cycle
            - time_s: Time in seconds (derived from sample_idx / SAMPLE_RATE)
            - Frequency_Hz, Frequency_MHz: Frequency values
            - Power1_W: Power in watts
            - RealImp_Ohm: Real impedance in ohms
            - ImgImp_Ohm: Imaginary impedance in ohms
            - source_file: Original filename
            
    Raises:
        SystemExit: If no valid octiv CSV files are found
    """
    print("=" * 72)
    print("SCANNING AND LOADING DATA")
    print(f"Input directory: {input_dir.resolve()}")
    
    rows = []
    file_count = 0
    
    for p in sorted(input_dir.rglob("*.csv")):
        unit, cycle = infer_unit_cycle(p.name)
        if unit is None or cycle is None:
            continue
        if "octiv" not in p.name.lower():
            continue

        df = load_octiv_targets(p)
        if df is None or df.empty:
            continue
        
        file_count += 1

        # Try to parse run metadata from consolidated filename
        unit_c, run_num, test_source, cycle_c = parse_run_metadata(p.name)
        if unit_c is not None:
            # Consolidated format: use extracted values
            run_label = f"{test_source}_run{run_num}"
        else:
            # Regular format: use default label
            run_label = "single"

        df.insert(0, "unit_id", unit)
        df.insert(1, "cycle", cycle)
        df.insert(2, "run_label", run_label)
        df.insert(3, "sample_idx", np.arange(len(df), dtype=int))
        df["source_file"] = p.name
        rows.append(df)

    if not rows:
        raise SystemExit("No octiv CSV files with Power1/Real/Imag impedance found. Check folder and filenames.")

    combined = pd.concat(rows, ignore_index=True)
    # Calculate time axis based on fixed sampling interval (0.01s = 100 Hz)
    combined['time_s'] = combined['sample_idx'] / SAMPLE_RATE
    
    print(f"Loaded {file_count} octiv CSV files")
    print(f"Total samples: {len(combined):,}")
    print(f"Units: {', '.join(sorted(combined['unit_id'].unique()))}")
    print(f"Cycles: {', '.join(map(str, sorted(combined['cycle'].unique())))}")
    print(f"Runs: {', '.join(sorted(combined['run_label'].unique()))}")
    print("=" * 72)
    
    return combined


def main():
    # no CLI arguments required; use hardcoded/defaults with timestamp
    now = datetime.now()
    timestamp = now.strftime("%Y%m%d_%H%M%S")

    if DEFAULT_INPUT_DIR.exists():
        input_dir = DEFAULT_INPUT_DIR
    else:
        input_dir = Path('.')
    if not input_dir.exists():
        raise SystemExit(f"Input dir does not exist: {input_dir}")

    lotname = input_dir.name
    plot_dir = input_dir / "graphs"

    output = f"combined_{timestamp}.csv"
    mat_output = f"combined_{timestamp}.mat" if savemat else None

    print(f"Using input directory: {input_dir.resolve()}")
    print(f"Output CSV: {output}")
    if mat_output:
        print(f"MAT file: {mat_output}")
    print(f"Plots will be written to: {plot_dir.resolve()}")

    # --- 1) Report which file types contain the target columns ---
    # We scan CSVs only for this report (fast + relevant to your question).
    hits = {"octiv_csv": 0, "other_csv": 0}
    for p in input_dir.rglob("*.csv"):
        if looks_like_octiv_with_targets(p) and "octiv" in p.name.lower():
            hits["octiv_csv"] += 1
        elif looks_like_octiv_with_targets(p):
            hits["other_csv"] += 1

    print("=" * 72)
    print("COLUMN LOCATION REPORT")
    print("Power1 + Real Imp 1 + Img Imp 1 found in:")
    print(f"  '*octiv*.csv' files: {hits['octiv_csv']}")
    print(f"  other .csv files:   {hits['other_csv']}")
    print("NOTE: generator '.log' files use a different table and won't have these columns. [3](https://recormedical1-my.sharepoint.com/personal/christian_hockenbury_recormedical_com/_layouts/15/Doc.aspx?sourcedoc=%7B6354D939-9BCC-4433-8D63-7082703F923B%7D&file=039466_1_octiv_py.csv&action=default&mobileredirect=true&DefaultItemOpen=1)")
    print("=" * 72)

    # --- 2) Extract & consolidate for ALL units/cycles ---
    rows = []
    for p in sorted(input_dir.rglob("*.csv")):
        unit, cycle = infer_unit_cycle(p.name)
        if unit is None or cycle is None:
            continue
        if "octiv" not in p.name.lower():
            continue

        df = load_octiv_targets(p)
        if df is None or df.empty:
            continue

        # Try to parse run metadata from consolidated filename
        unit_c, run_num, test_source, cycle_c = parse_run_metadata(p.name)
        if unit_c is not None:
            # Consolidated format: use extracted values
            run_label = f"{test_source}_run{run_num}"
        else:
            # Regular format: use default label
            run_label = "single"

        df.insert(0, "unit_id", unit)
        df.insert(1, "cycle", cycle)
        df.insert(2, "run_label", run_label)
        df.insert(3, "sample_idx", np.arange(len(df), dtype=int))
        df["source_file"] = p.name
        rows.append(df)

    if not rows:
        raise SystemExit("No Octiv CSVs with Power1/Real/Imag impedance found (check filenames / folder).")

    combined = pd.concat(rows, ignore_index=True)
    # calculate time axis based on fixed sampling interval (0.01s)
    combined['time_s'] = combined['sample_idx'] / SAMPLE_RATE
    # combined.to_csv(output, index=False)

    # print("EXTRACTION COMPLETE")
    # print(f"Output CSV: {Path(output).resolve()}")

    # optional MATLAB export
    if mat_output:
        if savemat is None:
            print("Skipping MATLAB export: scipy not installed.")
        else:
            # put matlab files in a dedicated folder under the input directory
            matlab_dir = input_dir / "matlab"
            matlab_dir.mkdir(parents=True, exist_ok=True)
            mat_path = matlab_dir / mat_output
            try:
                # convert DataFrame to dict of arrays
                mat_dict = {col: combined[col].values for col in combined.columns}
                # also provide grouping by unit/cycle if desired
                savemat(mat_path, mat_dict)
                print(f"MAT file written to: {mat_path.resolve()}")
            except Exception as e:
                print(f"Warning: MATLAB export failed ({e}). Continuing with CSV output.")

            # create a MATLAB script that loops through units and cycles
            mscript = mat_path.with_suffix('.m')
            with open(mscript, 'w') as f:
                f.write("%% Auto-generated MATLAB plot script - one figure per unit/cycle\n")
                f.write("data = load('" + str(mat_path.name) + "');\n")
                f.write("% data contains arrays: unit_id, cycle, sample_idx, time_s, Power1_W, RealImp_Ohm, ImgImp_Ohm\n")
                f.write("units = unique(data.unit_id);\n")
                f.write("for ui = 1:numel(units)\n")
                f.write("    u = units{ui};\n")
                f.write("    mask_u = strcmp(data.unit_id,u);\n")
                f.write("    cycles = unique(data.cycle(mask_u));\n")
                f.write("    for ci = 1:numel(cycles)\n")
                f.write("        c = cycles(ci);\n")
                f.write("        mask = mask_u & (data.cycle==c);\n")
                f.write("        figure;\n")
                f.write("        x = data.time_s(mask);\n")
                f.write("        plot(x, data.Power1_W(mask), '-o'); hold on;\n")
                f.write("        plot(x, data.RealImp_Ohm(mask), '-x');\n")
                f.write("        plot(x, data.ImgImp_Ohm(mask), '-s');\n")
                f.write("        xlabel('time (s)');\n")
                f.write("        ylabel('value');\n")
                f.write("        legend('Power1 (W)','RealImp (\\Omega)','ImgImp (\\Omega)');\n")
                f.write("        title(sprintf('Unit %s cycle %d', u, c));\n")
                f.write("        hold off;\n")
                f.write("    end\n")
                f.write("end\n")
            print(f"MATLAB script written to: {mscript.resolve()}")
    print(f"Rows: {len(combined):,}")
    print("Units:", ", ".join(sorted(combined["unit_id"].unique())))
    print("Cycles:", ", ".join(map(str, sorted(combined["cycle"].unique()))))

    # optionally generate plots per unit (plot_dir already computed above)
    if plot_dir:
        plot_dir.mkdir(parents=True, exist_ok=True)
        for unit in sorted(combined["unit_id"].unique()):
            print(f"Plotting all cycles for unit {unit}...", flush=True)
            try:
                plot_unit(combined, unit, plot_dir)
            except Exception as e:
                print(f"  error plotting {unit}: {e}", flush=True)
        print(f"Plots written to: {plot_dir.resolve()}")
    print("=" * 72)


if __name__ == "__main__":
    main()