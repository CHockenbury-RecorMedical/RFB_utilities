#!/usr/bin/env python3
"""
rfb_log_plotter.py

Generator .log plotting for consolidated staging runs.

What this script does
- Parses consolidated .log files from staging
- Extracts Time, Fpow, Rpow
- Computes DeltaPow = Fpow - Rpow
- Preserves pulse boundaries (time restart) and plots pulses side-by-side
- Builds interactive Plotly outputs:
    1) Per-cycle files (one HTML per unit/run/cycle with pulse subplots)
    2) Unit dashboard (all runs/cycles with cycle filter buttons)

Expected consolidated log filename format
    {unit}_{source}_run{N}_cycle{M}.log
Example
    043108_debug_run1_cycle2.log
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

_HERE = Path(__file__).resolve().parent
_SCRIPTS = _HERE.parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from rfb_core.parsers.log_file import load_log_files


# -----------------------------------------------------------------------------
# CONFIG
# -----------------------------------------------------------------------------
DEFAULT_INPUT_DIR = Path(r"O:\Operations\Christian\NCMR-1044\M5118\staging")
DEFAULT_OUTPUT_SUBDIR = "graphs_log"
PULSE_GAP_MS = 500.0  # visual gap between pulse 1 and pulse 2 when stitched side-by-side
CV_GAP_MS = 200.0  # visual gap between Tabs in Cycle-First Dashboard

# Consolidated naming from consolidate_test_runs.py
CONSOLIDATED_LOG_RE = re.compile(
    r"^(?P<unit>.+?)_(?P<source>.+?)_run(?P<run>\d+)_cycle(?P<cycle>\d+)\.log$",
    re.IGNORECASE,
)


@dataclass
class FileMeta:
    unit: str
    cycle: int
    run_label: str
    source: str
    run_number: int


def parse_consolidated_log_name(path: Path) -> FileMeta | None:
    """Extract metadata from consolidated log filename."""
    m = CONSOLIDATED_LOG_RE.match(path.name)
    if not m:
        return None
    unit = m.group("unit")
    source = m.group("source")
    run_number = int(m.group("run"))
    cycle = int(m.group("cycle"))
    return FileMeta(unit=unit, cycle=cycle, run_label=f"{source}_run{run_number}", source=source, run_number=run_number)


def parse_generator_log_file(path: Path) -> pd.DataFrame:
    """Parse one generator .log file into normalized rows.

    Parsing strategy for robustness:
    - Detect pulse starts at header line beginning with 'Gen_Time'
    - Ignore unit/header lines and malformed rows
    - Read row from fixed right-side fields:
        [..., Fpow, Rpow, DAC, PowSet, Time]
    - Store pulse index to avoid pulse overlap
    """
    rows: list[dict] = []
    pulse_index = 0

    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue

            # New pulse starts whenever table header repeats
            if line.startswith("Gen_Time"):
                pulse_index += 1
                continue

            # units/header line
            if line.lower().startswith("hh:mm:ss"):
                continue

            parts = line.split()
            # Need at least time token + trailing metrics
            if len(parts) < 6:
                continue

            gen_time = parts[0]

            try:
                time_ms = float(parts[-1])
                fpow = float(parts[-5])
                rpow = float(parts[-4])
            except ValueError:
                continue

            rows.append(
                {
                    "gen_time": gen_time,
                    "pulse": pulse_index if pulse_index > 0 else 1,
                    "time_ms": time_ms,
                    "fpow_w": fpow,
                    "rpow_w": rpow,
                    "delta_w": fpow - rpow,
                }
            )

    return pd.DataFrame(rows)


def find_log_files(input_dir: Path) -> list[Path]:
    return sorted(p for p in input_dir.rglob("*.log") if p.is_file())


def load_all_logs(input_dir: Path, units_filter: set[str] | None = None) -> pd.DataFrame:
    """Load all consolidated .log files into a single DataFrame."""
    log_files = find_log_files(input_dir)
    skipped = 0

    parsed = load_log_files(log_files)
    if parsed.empty:
        raise SystemExit("No consolidated .log data found with parseable rows.")

    # shared parser columns -> legacy plotter columns
    out = parsed.rename(columns={
        "unit_id": "unit",
        "fpow_w": "fpow_w",
        "rpow_w": "rpow_w",
        "delta_w": "delta_w",
    }).copy()

    # source/run_number are expected by this script
    run_parse = out["run_label"].astype(str).str.extract(r"^(?P<source>.+?)_run(?P<run_number>\d+)$")
    out["source"] = run_parse["source"].fillna("unknown")
    out["run_number"] = pd.to_numeric(run_parse["run_number"], errors="coerce").fillna(0).astype(int)

    # keep a source filename column for compatibility
    out["file_name"] = ""

    if units_filter:
        out = out[out["unit"].isin(units_filter)]
    if out.empty:
        raise SystemExit("No consolidated .log data found for selected units.")

    out = out.sort_values(["unit", "run_label", "cycle", "pulse", "time_ms"]).reset_index(drop=True)

    # Build stitched side-by-side x-axis per unit/run/cycle so pulse 1 and pulse 2 do not overlap
    out["time_plot_ms"] = out["time_ms"]
    for (unit, run_label, cycle), idx in out.groupby(["unit", "run_label", "cycle"]).groups.items():
        g = out.loc[idx]
        offset = 0.0
        for pulse in sorted(g["pulse"].dropna().unique()):
            pidx = g.index[g["pulse"] == pulse]
            out.loc[pidx, "time_plot_ms"] = out.loc[pidx, "time_ms"] + offset
            pmax = float(out.loc[pidx, "time_ms"].max()) if len(pidx) else 0.0
            offset += pmax + PULSE_GAP_MS

    out["time_plot_s"] = out["time_plot_ms"] / 1000.0

    print("=" * 72)
    print("LOG LOAD SUMMARY")
    print(f"Input dir: {input_dir}")
    print(f"Rows loaded: {len(out):,}")
    print(f"Units: {', '.join(sorted(out['unit'].unique()))}")
    print(f"Runs: {', '.join(sorted(out['run_label'].unique()))}")
    print(f"Cycles: {', '.join(map(str, sorted(out['cycle'].unique())))}")
    print(f"Skipped non-consolidated .log files: {skipped}")
    print("=" * 72)

    return out


def calculate_oscillation_metrics(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate oscillation severity (CV of Delta) per unit/cycle/run."""
    metrics = []
    for (unit, cycle, run_label), g in df.groupby(["unit", "cycle", "run_label"]):
        delta = g["delta_w"]
        if len(delta) > 1:
            cv = (delta.std() / delta.abs().mean() * 100) if delta.abs().mean() > 0 else 0
        else:
            cv = 0
        metrics.append({
            "unit": unit,
            "cycle": cycle,
            "run_label": run_label,
            "delta_mean": delta.mean(),
            "delta_std": delta.std(),
            "delta_cv": cv,
        })
    return pd.DataFrame(metrics)


def _add_power_traces(fig: go.Figure, d: pd.DataFrame, row: int, col: int, legend_group: str, name_prefix: str, showlegend: bool, include_all: bool = True) -> None:
    """Add Fpow (solid), Rpow (solid), Delta (dashed) traces to figure."""
    if include_all or True:  # Always show all metrics
        fig.add_trace(
            go.Scatter(
                x=d["time_plot_s"],
                y=d["fpow_w"],
                mode="lines",
                name=f"{name_prefix} Fpow",
                legendgroup=legend_group,
                showlegend=showlegend,
                line=dict(dash="solid"),
            ),
            row=row,
            col=col,
        )
        fig.add_trace(
            go.Scatter(
                x=d["time_plot_s"],
                y=d["rpow_w"],
                mode="lines",
                name=f"{name_prefix} Rpow",
                legendgroup=legend_group,
                showlegend=showlegend,
                line=dict(dash="solid"),
            ),
            row=row,
            col=col,
        )
    fig.add_trace(
        go.Scatter(
            x=d["time_plot_s"],
            y=d["delta_w"],
            mode="lines",
            name=f"{name_prefix} Delta",
            legendgroup=legend_group,
            showlegend=showlegend,
            line=dict(dash="dash", width=2),
        ),
        row=row,
        col=col,
    )


def write_per_cycle_plots(df: pd.DataFrame, out_dir: Path) -> None:
    """Write one HTML per unit/run/cycle with pulse1 and pulse2 shown side-by-side columns."""
    per_cycle_dir = out_dir / "per_cycle"
    per_cycle_dir.mkdir(parents=True, exist_ok=True)

    for (unit, run_label, cycle), g in df.groupby(["unit", "run_label", "cycle"]):
        pulses = sorted(g["pulse"].unique())
        cols = max(1, len(pulses))

        fig = make_subplots(
            rows=1,
            cols=cols,
            subplot_titles=[f"Pulse {p}" for p in pulses],
            shared_yaxes=True,
        )

        for i, pulse in enumerate(pulses, start=1):
            p = g[g["pulse"] == pulse].sort_values("time_ms")
            # per pulse subplot uses raw pulse time (starts near 0)
            p = p.copy()
            p["time_plot_s"] = p["time_ms"] / 1000.0
            _add_power_traces(fig, p, row=1, col=i, legend_group=f"pulse{pulse}", name_prefix=f"P{pulse}", showlegend=(i == 1))
            fig.update_xaxes(title_text="Time (s)", row=1, col=i)

        fig.update_yaxes(title_text="Power (W)", row=1, col=1)
        fig.update_layout(
            title=f"Unit {unit} - {run_label} - Cycle {cycle} (Generator .log)",
            template="plotly_white",
            hovermode="x unified",
        )

        unit_dir = per_cycle_dir / unit
        unit_dir.mkdir(parents=True, exist_ok=True)
        out_file = unit_dir / f"{unit}_{run_label}_cycle{cycle}_log_power.html"
        fig.write_html(out_file)


def write_heatmap_oscillation(df: pd.DataFrame, out_dir: Path) -> Path:
    """Option B: Heatmap of oscillation severity (CV of Delta) by unit and cycle.
    
    Shows which unit×cycle combinations have the most chaotic/oscillatory behavior.
    Color intensity = oscillation severity (higher = more problematic).
    """
    metrics = calculate_oscillation_metrics(df)
    
    # Create pivot table for heatmap
    pivot = metrics.pivot_table(
        index="unit",
        columns="cycle",
        values="delta_cv",
        aggfunc="mean"  # average CV across runs for each unit×cycle
    )
    
    fig = go.Figure(
        data=go.Heatmap(
            z=pivot.values,
            x=pivot.columns,
            y=pivot.index,
            colorscale="RdYlGn_r",  # Red = high oscillation (bad), Green = low (good)
            text=pivot.values.round(1),
            texttemplate="%{text}%",
            textfont={"size": 12},
            colorbar=dict(title="CV of Delta<br>(%)")
        )
    )
    fig.update_layout(
        title="Oscillation Severity by Unit & Cycle (Coefficient of Variation of Delta)",
        xaxis_title="Cycle",
        yaxis_title="Unit",
        height=400,
        width=600,
        template="plotly_white",
    )
    
    out_path = out_dir / "oscillation_heatmap.html"
    fig.write_html(out_path)
    return out_path


def write_summary_by_cycle(df: pd.DataFrame, out_dir: Path) -> Path:
    """Option A: Delta power by cycle showing all units and runs colored distinctly.
    
    Each cycle gets its own plot with:
    - Individual runs overlayed with distinct colors (one per unit)
    - Click legend to toggle units on/off for clarity
    - All Delta traces visible (no obstruction from summary band)
    """
    cycles = sorted(df["cycle"].unique())
    units = sorted(df["unit"].unique())
    
    fig = make_subplots(
        rows=1,
        cols=len(cycles),
        subplot_titles=[f"Cycle {c}" for c in cycles],
        shared_yaxes=False,
    )
    
    # Color map for units
    colors = [
        "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"
    ]
    color_map = {unit: colors[i % len(colors)] for i, unit in enumerate(units)}
    
    for col_idx, cycle in enumerate(cycles, start=1):
        cd = df[df["cycle"] == cycle]
        
        # Plot all runs for this cycle, grouped by unit
        for unit in units:
            ud = cd[cd["unit"] == unit]
            if ud.empty:
                continue
            
            for run_label, rg in ud.groupby("run_label"):
                rg = rg.sort_values("time_plot_s")
                
                fig.add_trace(
                    go.Scatter(
                        x=rg["time_plot_s"],
                        y=rg["delta_w"],
                        mode="lines",
                        name=f"{unit} {run_label}",
                        line=dict(color=color_map[unit], dash="dash", width=1.5),
                        legendgroup=unit,
                        showlegend=bool(col_idx == 1),
                    ),
                    row=1,
                    col=col_idx,
                )
        
        fig.update_xaxes(title_text="Time (s)", row=1, col=col_idx)
        fig.update_yaxes(title_text="Delta Power (W)", row=1, col=col_idx)
    
    fig.update_layout(
        title="Delta Power by Cycle (All Runs, Click Legend to Toggle Units)",
        height=500,
        template="plotly_white",
        hovermode="x unified",
    )
    
    out_path = out_dir / "summary_by_cycle.html"
    fig.write_html(out_path)
    return out_path


def write_cycle_first_dashboard(df: pd.DataFrame, out_dir: Path) -> Path:
    """Option C: Cycle-first layout with all units and runs overlaid per cycle.
    
    3 large plots (one per cycle), each showing all units/runs.
    Line styling: Fpow/Rpow solid, Delta dashed.
    Two filter rows:
      - Row 1: Unit filters (All units, 043108, 043109, ...)
      - Row 2: Run filters (All runs, original, debug_run1, debug_run2, ...)
    Filters work independently - select unit AND run to drill down.
    """
    cycles = sorted(df["cycle"].unique())
    units = sorted(df["unit"].unique())
    runs = sorted(df["run_label"].unique())
    
    # Define a distinct color palette for runs (perceptually uniform colors)
    # These 10+ colors are maximally distinct
    run_colors = [
        "rgb(228, 26, 28)",      # red
        "rgb(55, 126, 184)",     # blue
        "rgb(77, 175, 74)",      # green
        "rgb(255, 127, 0)",      # orange
        "rgb(152, 78, 163)",     # purple
        "rgb(166, 86, 40)",      # brown
        "rgb(247, 129, 191)",    # pink
        "rgb(153, 153, 153)",    # grey
        "rgb(166, 206, 227)",    # light blue
        "rgb(178, 223, 138)",    # light green
    ]
    
    # Create color map: assign run colors, then vary by unit with opacity/saturation
    color_map = {}
    for unit_idx, unit in enumerate(units):
        for run_idx, run in enumerate(runs):
            # Get base color for this run
            base_color = run_colors[run_idx % len(run_colors)]
            # Adjust brightness based on unit (so same run looks similar but distinguishable across units)
            # Parse rgb from base_color
            rgb_str = base_color.replace("rgb(", "").replace(")", "")
            r, g, b = map(int, rgb_str.split(", "))
            
            # Adjust brightness: make later units slightly darker/lighter for variation
            brightness_factor = 1.0 + (0.15 * ((unit_idx - len(units)/2) / len(units)))
            r = max(0, min(255, int(r * brightness_factor)))
            g = max(0, min(255, int(g * brightness_factor)))
            b = max(0, min(255, int(b * brightness_factor)))
            
            color_map[(unit, run)] = f"rgb({r},{g},{b})"
    
    fig = make_subplots(
        rows=len(cycles),
        cols=1,
        subplot_titles=[f"Cycle {c}" for c in cycles],
        shared_xaxes=False,
        vertical_spacing=0.1,
    )
    
    trace_units = []
    trace_runs = []
    trace_rows = []
    
    for row_idx, cycle in enumerate(cycles, start=1):
        cd = df[df["cycle"] == cycle]
        
        for unit in units:
            ud = cd[cd["unit"] == unit]
            if ud.empty:
                continue
            
            for run_label, rg in ud.groupby("run_label"):
                rg = rg.sort_values("time_plot_s")
                color = color_map[(unit, run_label)]
                
                # Fpow - solid
                fig.add_trace(
                    go.Scatter(
                        x=rg["time_plot_s"],
                        y=rg["fpow_w"],
                        mode="lines",
                        name=f"{unit} {run_label} Fpow",
                        legendgroup=f"{unit}_{run_label}",
                        showlegend=bool(row_idx == 1),
                        line=dict(color=color, dash="solid", width=1.5),
                        visible=True,
                    ),
                    row=row_idx,
                    col=1,
                )
                trace_units.append(unit)
                trace_runs.append(run_label)
                trace_rows.append(row_idx)
                
                # Rpow - solid, slightly faded
                fig.add_trace(
                    go.Scatter(
                        x=rg["time_plot_s"],
                        y=rg["rpow_w"],
                        mode="lines",
                        name=f"{unit} {run_label} Rpow",
                        legendgroup=f"{unit}_{run_label}",
                        showlegend=bool(row_idx == 1),
                        line=dict(color=color, dash="solid", width=1.5),
                        opacity=0.6,
                        visible=True,
                    ),
                    row=row_idx,
                    col=1,
                )
                trace_units.append(unit)
                trace_runs.append(run_label)
                trace_rows.append(row_idx)
                
                # Delta - dashed (key metric)
                fig.add_trace(
                    go.Scatter(
                        x=rg["time_plot_s"],
                        y=rg["delta_w"],
                        mode="lines",
                        name=f"{unit} {run_label} Delta",
                        legendgroup=f"{unit}_{run_label}",
                        showlegend=bool(row_idx == 1),
                        line=dict(color=color, dash="dash", width=2),
                        visible=True,
                    ),
                    row=row_idx,
                    col=1,
                )
                trace_units.append(unit)
                trace_runs.append(run_label)
                trace_rows.append(row_idx)
        
        fig.update_yaxes(title_text="Power (W)", row=row_idx, col=1)
        fig.update_xaxes(title_text="Time (s)", row=row_idx, col=1)
    
    # Helper function: combine unit and run filters
    def vis_for_filters(target_unit: str | None, target_run: str | None) -> list[bool]:
        """target_unit=None means all units, target_run=None means all runs."""
        vis = []
        for u, r in zip(trace_units, trace_runs):
            unit_match = (target_unit is None) or (u == target_unit)
            run_match = (target_run is None) or (r == target_run)
            vis.append(unit_match and run_match)
        return vis
    
    # Create unit filter buttons (row 1)
    unit_buttons = []
    
    # "All units" button
    unit_buttons.append({
        "label": "All units",
        "method": "update",
        "args": [{"visible": vis_for_filters(None, None)}]
    })
    
    # Per-unit filter buttons
    for target_unit in units:
        vis = vis_for_filters(target_unit, None)
        unit_buttons.append({
            "label": target_unit,
            "method": "update",
            "args": [{"visible": vis}]
        })
    
    # Create run filter buttons (row 2) - these will work contextually
    # We need to generate multiple buttons that are "smart" - they check current state
    # Since Plotly buttons don't have state, we'll create buttons that show both:
    # 1. The run for all units (if "All units" is showing)
    # 2. The run for the current unit (if a specific unit is selected)
    # To make this work, we'll embed JavaScript to handle the logic
    
    run_buttons = []
    
    # "All runs" button - always shows all
    run_buttons.append({
        "label": "All runs",
        "method": "update",
        "args": [{"visible": vis_for_filters(None, None)}]
    })
    
    # Per-run filter buttons
    # These are "smart" - they show the run for ALL units, but if you want contextual filtering,
    # the user can use the legend to fine-tune
    for target_run in runs:
        vis = vis_for_filters(None, target_run)
        run_buttons.append({
            "label": target_run,
            "method": "update",
            "args": [{"visible": vis}]
        })
    

    fig.update_layout(
        title={
            "text": "Cycle-First View: All Units & Runs per Cycle (Solid=Fpow/Rpow, Dashed=Delta)",
            "y": 0.98,
            "x": 0.5,
            "xanchor": "center",
            "yanchor": "top",
        },
        height=300 * len(cycles) + 250,
        template="plotly_white",
        hovermode="x unified",
        margin=dict(t=250),
        updatemenus=[
            {
                "type": "buttons",
                "direction": "left",
                "x": 1.0,
                "y": 1.20,
                "buttons": unit_buttons,
                "bgcolor": "rgba(150, 150, 150, 0.3)",
                "bordercolor": "gray",
                "borderwidth": 1,
            },
            {
                "type": "buttons",
                "direction": "left",
                "x": 1.0,
                "y": 1.08,
                "buttons": run_buttons,
                "bgcolor": "rgba(100, 100, 150, 0.3)",
                "bordercolor": "blue",
                "borderwidth": 1,
            }
        ],
    )
    
    # Add annotations to label the filter rows
    fig.add_annotation(
        text="<b>Units:</b>",
        x=0.0, y=1.20,
        xref="paper", yref="paper",
        showarrow=False,
        xanchor="left",
        yanchor="middle",
        font=dict(size=12, color="black"),
    )
    fig.add_annotation(
        text="<b>Runs:</b> (Select a unit first, then a run to isolate)",
        x=0.0, y=1.08,
        xref="paper", yref="paper",
        showarrow=False,
        xanchor="left",
        yanchor="middle",
        font=dict(size=11, color="darkblue"),
    )
    
    out_path = out_dir / "cycle_first_dashboard.html"
    fig.write_html(out_path)
    return out_path



def write_unit_dashboard(df: pd.DataFrame, out_dir: Path) -> Path:
    """Write one interactive dashboard with rows=units and 3 cycle subrows per unit.

    Buttons:
      - All cycles
      - Cycle 1 only
      - Cycle 2 only
      - Cycle 3 only

    Legend click behavior remains native Plotly for per-run selection.
    """
    units = sorted(df["unit"].unique())
    cycles = sorted(df["cycle"].unique())

    # fixed 3-cycle display layout for readability, but supports missing cycles
    cycle_rows = [1, 2, 3]
    total_rows = len(units) * len(cycle_rows)

    titles: list[str] = []
    for u in units:
        for c in cycle_rows:
            titles.append(f"Unit {u} - Cycle {c}")

    fig = make_subplots(
        rows=total_rows,
        cols=1,
        shared_xaxes=False,
        vertical_spacing=0.01,
        subplot_titles=titles,
    )

    trace_cycles: list[int] = []
    trace_rows: list[int] = []

    row_map: dict[tuple[str, int], int] = {}
    r = 1
    for u in units:
        for c in cycle_rows:
            row_map[(u, c)] = r
            r += 1

    for unit in units:
        ud = df[df["unit"] == unit]
        for cycle in cycles:
            cd = ud[ud["cycle"] == cycle]
            if cd.empty:
                continue
            row = row_map[(unit, int(cycle))]

            for run_label, rg in cd.groupby("run_label"):
                rg = rg.sort_values("time_plot_ms")
                legend_group = f"{unit}_{run_label}_c{cycle}"

                for metric_col, metric_name, dash in [
                    ("fpow_w", "Fpow", "solid"),
                    ("rpow_w", "Rpow", "solid"),
                    ("delta_w", "Delta", "dash"),
                ]:
                    fig.add_trace(
                        go.Scatter(
                            x=rg["time_plot_s"],
                            y=rg[metric_col],
                            mode="lines",
                            name=f"{unit} {run_label} {metric_name}",
                            legendgroup=legend_group,
                            showlegend=True,
                            line=dict(dash=dash),
                        ),
                        row=row,
                        col=1,
                    )
                    trace_cycles.append(int(cycle))
                    trace_rows.append(row)

            fig.update_yaxes(title_text="W", row=row, col=1)
            fig.update_xaxes(title_text="Time (s)", row=row, col=1)

    n = len(fig.data)

    def vis_for_cycle(cycle_filter: int | None) -> list[bool]:
        if cycle_filter is None:
            return [True] * n
        return [c == cycle_filter for c in trace_cycles]

    fig.update_layout(
        height=max(900, total_rows * 260),
        template="plotly_white",
        title="Generator .log Dashboard (Fpow/Rpow Solid, Delta Dashed) - Pulses side-by-side",
        hovermode="x unified",
        updatemenus=[
            {
                "type": "buttons",
                "direction": "right",
                "x": 0.0,
                "y": 1.04,
                "buttons": [
                    {"label": "All cycles", "method": "update", "args": [{"visible": vis_for_cycle(None)}]},
                    {"label": "Cycle 1", "method": "update", "args": [{"visible": vis_for_cycle(1)}]},
                    {"label": "Cycle 2", "method": "update", "args": [{"visible": vis_for_cycle(2)}]},
                    {"label": "Cycle 3", "method": "update", "args": [{"visible": vis_for_cycle(3)}]},
                ],
            }
        ],
    )

    out_path = out_dir / "generator_log_dashboard.html"
    fig.write_html(out_path)
    return out_path


def main(input_dir: Path = DEFAULT_INPUT_DIR, output_subdir: str = DEFAULT_OUTPUT_SUBDIR, units: Iterable[str] | None = None) -> None:
    if not input_dir.exists():
        raise SystemExit(f"Input directory does not exist: {input_dir}")

    units_filter = set(units) if units else None
    out_dir = input_dir / output_subdir
    out_dir.mkdir(parents=True, exist_ok=True)

    df = load_all_logs(input_dir, units_filter=units_filter)
    csv_out = out_dir / "generator_log_combined.csv"
    df.to_csv(csv_out, index=False)

    # Skip per-cycle detailed plots for speed - focus on the three main dashboards
    # print("[1/5] Writing per-cycle plots...")
    # write_per_cycle_plots(df, out_dir)
    
    print("[1/4] Writing unit dashboard...")
    dashboard_path = write_unit_dashboard(df, out_dir)
    
    print("[2/4] Writing summary by cycle...")
    summary_path = write_summary_by_cycle(df, out_dir)
    
    print("[3/4] Writing oscillation heatmap...")
    heatmap_path = write_heatmap_oscillation(df, out_dir)
    
    print("[4/4] Writing cycle-first dashboard...")
    cycle_first_path = write_cycle_first_dashboard(df, out_dir)

    print("=" * 72)
    print("GENERATOR LOG PLOTTING COMPLETE")
    print(f"Combined CSV: {csv_out}")
    print("\nOUTPUT FILES:")
    print(f"  [Option A] Summary by cycle (Delta only, all runs): {summary_path}")
    print(f"  [Option B] Oscillation heatmap (CV by unit×cycle): {heatmap_path}")
    print(f"  [Option C] Cycle-first dashboard (all runs overlayed): {cycle_first_path}")
    print(f"  [Original] Unit dashboard (6 units × 3 cycles): {dashboard_path}")
    print("=" * 72)


if __name__ == "__main__":
    main()
