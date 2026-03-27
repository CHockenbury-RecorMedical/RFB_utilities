#!/usr/bin/env python3
"""
extract_power_impedance.py

What it does (no database):
1) Scans a folder and REPORTS which file types contain:
   - Power1
   - Real Imp 1
   - Img Imp 1
2) Extracts those columns from *all* Octiv CSVs across *all units* and *all cycles*
   (e.g., UNIT_1_octiv_py.csv, UNIT_2_octiv_py.csv, ...), and writes ONE consolidated CSV.

Based on your example set, the columns you want live in "*_octiv_py.csv" files. [1](https://recormedical1-my.sharepoint.com/personal/christian_hockenbury_recormedical_com/_layouts/15/Doc.aspx?sourcedoc=%7B5272DB7E-F806-4517-85AC-30CCE652C08A%7D&file=043110.csv&action=default&mobileredirect=true)[2](https://recormedical1-my.sharepoint.com/personal/christian_hockenbury_recormedical_com/_layouts/15/Doc.aspx?sourcedoc=%7B6B96CDAB-63A6-4CD0-8AD9-054FCDFEE5A8%7D&file=039466A_1_octiv_py.csv&action=default&mobileredirect=true&DefaultItemOpen=1)
Generator ".log" files are a different table format and do not contain those columns. [3](https://recormedical1-my.sharepoint.com/personal/christian_hockenbury_recormedical_com/_layouts/15/Doc.aspx?sourcedoc=%7B6354D939-9BCC-4433-8D63-7082703F923B%7D&file=039466_1_octiv_py.csv&action=default&mobileredirect=true&DefaultItemOpen=1)

Usage:
  python extract_power_impedance.py --input-dir "C:\\path\\to\\folder" --output combined_octiv_power_impedance.csv

Output columns:
  unit_id, cycle, sample_idx, Frequency_Hz, Frequency_MHz, Power1_W, RealImp_Ohm, ImgImp_Ohm, source_file

Note: the plotting routines now use `sample_idx` for the x-axis and create a
separate HTML file for each combination of unit and cycle.  If you only need
MATLAB output, use the `--mat-output` flag and omit `--plot-dir`.

Note: writing HTML plots directly to a network share can be slow; the script
prints progress for each unit so you can watch it work.  If you interrupt early,
not all graphs will have been produced.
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

# fallback input directory used when no --input-dir argument is supplied
# update this constant if you regularly run the script on a different lot/share
DEFAULT_INPUT_DIR = Path(r'O:\Operations\Christian\NCMR-1044\M5118')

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


# Column candidates (handles small naming differences)
COL_CANDIDATES = {
    "freq": ["Frequency", "Freq", "frequency"],
    "power": ["Power1", "Power 1", "Power_1"],
    "real": ["Real Imp 1", "Real_Imp_1", "RealImp1", "Real Impedance 1"],
    "imag": ["Img Imp 1", "Img_Imp_1", "Imag Imp 1", "Imag_Imp_1", "ImgImp1"],
}


def infer_unit_cycle(filename: str):
    m = OCTIV_NAME_RE.match(filename)
    if not m:
        return None, None
    return m.group("unit"), int(m.group("cycle"))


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



def plot_unit(df: pd.DataFrame, unit: str, out_dir: Path):
    """Generate overlay plots for each cycle of a unit and write HTML files.

    The x-axis defaults to `sample_idx` (raw sample index) but if a time column
    (`time_s`) exists it is used instead, representing seconds elapsed based
    on the supplied sampling frequency. One HTML file is created per
    unit/cycle pair so each cycle can be inspected separately.
    """
    sub = df[df["unit_id"] == unit]
    if sub.empty:
        return

    for cycle, cycle_df in sub.groupby("cycle"):
        print(f"  creating plot for cycle {cycle} of unit {unit}...", flush=True)
        cycle_df = cycle_df.sort_values("sample_idx")
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        xvals = cycle_df["time_s"] if "time_s" in cycle_df.columns else cycle_df["sample_idx"]
        fig.add_trace(
            go.Scatter(
                x=xvals,
                y=cycle_df["Power1_W"],
                mode="lines",
                name="Power1 (W)",
            ),
            secondary_y=False,
        )
        fig.add_trace(
            go.Scatter(
                x=xvals,
                y=cycle_df["RealImp_Ohm"],
                mode="lines",
                name="Real Impedance (Ω)",
            ),
            secondary_y=True,
        )
        fig.add_trace(
            go.Scatter(
                x=xvals,
                y=cycle_df["ImgImp_Ohm"],
                mode="lines",
                name="Imag Impedance (Ω)",
            ),
            secondary_y=True,
        )

        xlabel = "Time (s)" if "time_s" in cycle_df.columns else "Sample index"
        fig.update_layout(
            title=f"Unit {unit} cycle {cycle} metrics",
            xaxis_title=xlabel,
            yaxis_title="Power1 (W)",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            template="plotly_white",
            margin=dict(l=50, r=50, t=50, b=50),
        )
        fig.update_yaxes(title_text="Power1 (W)", secondary_y=False)
        fig.update_yaxes(title_text="Impedance (Ω)", secondary_y=True)

        out_file = out_dir / f"{unit}_cycle{cycle}_metrics.html"
        fig.write_html(out_file)


def main():
    # no command-line arguments required; defaults are hardcoded/timestamped
    now = datetime.now()
    timestamp = now.strftime("%Y%m%d_%H%M%S")

    # determine which directory to scan
    if DEFAULT_INPUT_DIR.exists():
        input_dir = DEFAULT_INPUT_DIR
    else:
        input_dir = Path('.')
    if not input_dir.exists():
        raise SystemExit(f"Input dir does not exist: {input_dir}")

    lotname = input_dir.name
    plot_dir = input_dir / "graphs" / lotname

    output = f"combined_{timestamp}.csv"
    mat_output = f"combined_{timestamp}.mat" if savemat else None
    sample_rate = None  # adjust here if you know the sampling frequency

    # show configured paths
    print(f"Using input directory: {input_dir.resolve()}")
    print(f"Output CSV: {output}")
    if mat_output:
        print(f"MAT file: {mat_output}")
    print(f"Plots will be written to: {plot_dir.resolve()}")

    # --- 1) Report which file types contain the target columns ---
    # We scan CSVs only for this report (fast + relevant to your question).
    hits = {"octiv_csv": 0, "other_csv": 0}
    for p in input_dir.glob("*.csv"):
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
    for p in sorted(input_dir.glob("*.csv")):
        unit, cycle = infer_unit_cycle(p.name)
        if unit is None or cycle is None:
            continue
        if "octiv" not in p.name.lower():
            continue

        df = load_octiv_targets(p)
        if df is None or df.empty:
            continue

        df.insert(0, "unit_id", unit)
        df.insert(1, "cycle", cycle)
        df.insert(2, "sample_idx", np.arange(len(df), dtype=int))
        df["source_file"] = p.name
        rows.append(df)

    if not rows:
        raise SystemExit("No Octiv CSVs with Power1/Real/Imag impedance found (check filenames / folder).")

    combined = pd.concat(rows, ignore_index=True)
    # if a sampling rate was given, add a time column (seconds)
    if sample_rate:
        combined['time_s'] = combined['sample_idx'] / sample_rate
    combined.to_csv(output, index=False)

    print("EXTRACTION COMPLETE")
    print(f"Output CSV: {Path(output).resolve()}")

    # optional MATLAB export
    if mat_output:
        if savemat is None:
            print("Skipping MATLAB export: scipy not installed.")
        else:
            mat_path = Path(mat_output)
            # convert DataFrame to dict of arrays
            mat_dict = {col: combined[col].values for col in combined.columns}
            # also provide grouping by unit/cycle if desired
            savemat(mat_path, mat_dict)
            print(f"MAT file written to: {mat_path.resolve()}")

            # create a MATLAB script that loops through units and cycles
            mscript = mat_path.with_suffix('.m')
            with open(mscript, 'w') as f:
                f.write("%% Auto-generated MATLAB plot script - one figure per unit/cycle\n")
                f.write("data = load('" + str(mat_path.name) + "');\n")
                f.write("% data contains arrays: unit_id, cycle, sample_idx, Power1_W, RealImp_Ohm, ImgImp_Ohm")
                if sample_rate:
                    f.write(", time_s\n")
                else:
                    f.write("\n")
                f.write("units = unique(data.unit_id);\n")
                f.write("for ui = 1:numel(units)\n")
                f.write("    u = units{ui};\n")
                f.write("    mask_u = strcmp(data.unit_id,u);\n")
                f.write("    cycles = unique(data.cycle(mask_u));\n")
                f.write("    for ci = 1:numel(cycles)\n")
                f.write("        c = cycles(ci);\n")
                f.write("        mask = mask_u & (data.cycle==c);\n")
                f.write("        figure;\n")
                # choose x variable
                if sample_rate:
                    f.write("        x = data.time_s(mask);\n")
                else:
                    f.write("        x = data.sample_idx(mask);\n")
                f.write("        plot(x, data.Power1_W(mask), '-o'); hold on;\n")
                f.write("        plot(x, data.RealImp_Ohm(mask), '-x');\n")
                f.write("        plot(x, data.ImgImp_Ohm(mask), '-s');\n")
                if sample_rate:
                    f.write("        xlabel('time (s)');\n")
                else:
                    f.write("        xlabel('sample\\_idx');\n")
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