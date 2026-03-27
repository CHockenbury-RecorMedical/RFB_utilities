#!/usr/bin/env python3
"""
dashboard_generators.py

Shared dashboard generation functions used by multiple visualization scripts.
Provides consistent, reusable dashboards for:
  - Poly data (Power1, RealImp, ImgImp)
  - Log data (Fpow, Rpow, Delta)
  - RFB Power data (Power)

This module ensures dashboard improvements are synced across all scripts that use them.

Usage:
    from dashboard_generators import create_poly_dashboard, create_log_dashboard, create_rfb_power_dashboard
    
    fig = create_poly_dashboard(df, metric_cols=['Power1', 'RealImp', 'ImgImp'])
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Color palette for runs
RUN_COLORS = [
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


def _legend_id_for_row(row_idx: int) -> str:
    """Return Plotly legend id for a given subplot row.

    Plotly uses `legend` (no suffix) for the first legend, then `legend2`, `legend3`, ...
    """
    return "legend" if row_idx == 1 else f"legend{row_idx}"


def _build_row_legend_layout(
    fig: go.Figure,
    n_rows: int,
    n_cols: int,
    x_pos: float = 1.02,
) -> dict:
    """Build per-row legend layout anchored to each row's y-axis domain.

    This keeps legend placement tied to subplot geometry so legend positions stay correct
    even if subplot spacing or margins change later.
    """
    legend_layout: dict[str, dict] = {}

    for row_idx in range(1, n_rows + 1):
        # Axis numbering in make_subplots is row-major; first column index for this row:
        axis_index = (row_idx - 1) * n_cols + 1
        yaxis_key = "yaxis" if axis_index == 1 else f"yaxis{axis_index}"
        yaxis_obj = getattr(fig.layout, yaxis_key, None)

        # Fallback if domain is unavailable
        if yaxis_obj is None or getattr(yaxis_obj, "domain", None) is None:
            top = 1.0 - ((row_idx - 1) / max(1, n_rows))
            bottom = 1.0 - (row_idx / max(1, n_rows))
        else:
            bottom, top = yaxis_obj.domain

        row_height = max(1e-6, top - bottom)
        # Place legend near top of its own row region (dynamic, domain-based)
        y_pos = top - 0.03 * row_height

        legend_layout[_legend_id_for_row(row_idx)] = dict(
            x=x_pos,
            y=y_pos,
            xanchor="left",
            yanchor="top",
            bgcolor="rgba(255, 255, 255, 0.85)",
            bordercolor="gray",
            borderwidth=1,
            font=dict(size=9),
            tracegroupgap=2,
        )

    return legend_layout


def _dynamic_height_from_legend_counts(
    row_legend_counts: dict[int, int],
    n_rows: int,
    base_per_row: int,
    top_bottom_extra: int,
) -> int:
    """Compute figure height so per-row legends fit without overlap."""
    max_items = max(row_legend_counts.values()) if row_legend_counts else 1
    estimated_legend_px = 26 + (max_items * 16)
    per_row_px = max(base_per_row, estimated_legend_px + 30)
    return int(per_row_px * n_rows + top_bottom_extra)


def create_cycle_first_dashboard(
    df: pd.DataFrame,
    metric_cols: list[str],
    plot_title: str = "Cycle-First Dashboard",
    run_colors: list[str] | None = None,
    y_axis_title: str = "Value",
) -> go.Figure:
    if run_colors is None:
        run_colors = RUN_COLORS

    cycles = sorted(df["cycle"].unique())
    units = sorted(df["unit_id"].unique())
    runs = sorted(df["run_label"].unique())

    color_map = {}
    for unit_idx, unit in enumerate(units):
        for run_idx, run in enumerate(runs):
            base_color = run_colors[run_idx % len(run_colors)]
            rgb_str = base_color.replace("rgb(", "").replace(")", "")
            r, g, b = map(int, rgb_str.split(", "))
            brightness_factor = 1.0 + (0.15 * ((unit_idx - len(units) / 2) / max(1, len(units))))
            r = max(0, min(255, int(r * brightness_factor)))
            g = max(0, min(255, int(g * brightness_factor)))
            b = max(0, min(255, int(b * brightness_factor)))
            color_map[(unit, run)] = f"rgb({r},{g},{b})"

    fig = make_subplots(
        rows=len(cycles),
        cols=1,
        subplot_titles=[f"Cycle {c}" for c in cycles],
        shared_xaxes=False,
        vertical_spacing=0.12,
    )

    row_legend_counts = {row_idx: 0 for row_idx in range(1, len(cycles) + 1)}

    for row_idx, cycle in enumerate(cycles, start=1):
        cycle_data = df[df["cycle"] == cycle]
        for unit in units:
            unit_data = cycle_data[cycle_data["unit_id"] == unit]
            if unit_data.empty:
                continue

            for run_label in runs:
                run_data = unit_data[unit_data["run_label"] == run_label]
                if run_data.empty:
                    continue

                run_data_sorted = run_data.sort_values("time_s")
                xvals = run_data_sorted["time_s"]
                color = color_map[(unit, run_label)]

                for metric_idx, metric_col in enumerate(metric_cols):
                    if metric_col not in run_data_sorted.columns:
                        continue

                    yvals = run_data_sorted[metric_col]
                    line_styles = ["solid", "dash", "dot"]
                    line_dash = line_styles[metric_idx % len(line_styles)]

                    legend_name = f"{run_label} | {unit}"
                    trace_name = f"{run_label} | {unit} | {metric_col}" if len(metric_cols) > 1 else legend_name
                    show_legend = metric_idx == 0
                    legend_id = _legend_id_for_row(row_idx)

                    fig.add_trace(
                        go.Scatter(
                            x=xvals,
                            y=yvals,
                            mode="lines",
                            name=legend_name if show_legend else trace_name,
                            line=dict(color=color, dash=line_dash, width=2),
                            legendgroup=f"{unit}_{run_label}",
                            legend=legend_id,
                            showlegend=show_legend,
                            hovertemplate=f"<b>{trace_name}</b><br>Time: %{{x:.2f}}s<br>Value: %{{y:.4f}}<extra></extra>",
                        ),
                        row=row_idx,
                        col=1,
                    )

                    if show_legend:
                        row_legend_counts[row_idx] += 1

    legend_layout = _build_row_legend_layout(fig=fig, n_rows=len(cycles), n_cols=1, x_pos=1.02)
    fig_height = _dynamic_height_from_legend_counts(row_legend_counts, len(cycles), base_per_row=280, top_bottom_extra=200)

    fig.update_layout(
        title=plot_title,
        height=fig_height,
        hovermode="x unified",
        updatemenus=[],
        margin=dict(t=220, b=80, l=80, r=320),
        showlegend=True,
        **legend_layout,
    )

    for i in range(1, len(cycles) + 1):
        fig.update_xaxes(title_text="Time (s)" if i == len(cycles) else None, row=i, col=1)
        fig.update_yaxes(title_text=y_axis_title, row=i, col=1)

    return fig


def create_cycle_first_dashboard_dual_column(
    df: pd.DataFrame,
    metric_cols: list[str],
    plot_title: str = "Cycle-First Dashboard",
    run_colors: list[str] | None = None,
    pulse_col: str = "pulse",
    y_axis_title: str = "Value",
) -> go.Figure:
    if run_colors is None:
        run_colors = RUN_COLORS

    cycles = sorted(df["cycle"].unique())
    units = sorted(df["unit_id"].unique())
    runs = sorted(df["run_label"].unique())
    pulses = sorted(df[pulse_col].unique())

    color_map = {}
    for unit_idx, unit in enumerate(units):
        for run_idx, run in enumerate(runs):
            base_color = run_colors[run_idx % len(run_colors)]
            rgb_str = base_color.replace("rgb(", "").replace(")", "")
            r, g, b = map(int, rgb_str.split(", "))
            brightness_factor = 1.0 + (0.15 * ((unit_idx - len(units) / 2) / max(1, len(units))))
            r = max(0, min(255, int(r * brightness_factor)))
            g = max(0, min(255, int(g * brightness_factor)))
            b = max(0, min(255, int(b * brightness_factor)))
            color_map[(unit, run)] = f"rgb({r},{g},{b})"

    fig = make_subplots(
        rows=len(cycles),
        cols=len(pulses),
        subplot_titles=tuple(f"Cycle {c}, Pulse {p}" for c in cycles for p in pulses),
        shared_xaxes=False,
        shared_yaxes=False,
        vertical_spacing=0.15,
        horizontal_spacing=0.12,
    )

    row_legend_counts = {row_idx: 0 for row_idx in range(1, len(cycles) + 1)}

    for row_idx, cycle in enumerate(cycles, start=1):
        cycle_data = df[df["cycle"] == cycle]
        for col_idx, pulse in enumerate(pulses, start=1):
            pulse_data = cycle_data[cycle_data[pulse_col] == pulse]

            for unit in units:
                unit_data = pulse_data[pulse_data["unit_id"] == unit]
                if unit_data.empty:
                    continue

                for run_label in runs:
                    run_data = unit_data[unit_data["run_label"] == run_label]
                    if run_data.empty:
                        continue

                    run_data_sorted = run_data.sort_values("time_s")
                    xvals = run_data_sorted["time_s"]
                    color = color_map[(unit, run_label)]

                    for metric_idx, metric_col in enumerate(metric_cols):
                        if metric_col not in run_data_sorted.columns:
                            continue

                        yvals = run_data_sorted[metric_col]
                        line_styles = ["solid", "dash", "dot"]
                        line_dash = line_styles[metric_idx % len(line_styles)]

                        legend_name = f"{run_label} | {unit}"
                        trace_name = f"{run_label} | {unit} | {metric_col}" if len(metric_cols) > 1 else legend_name

                        legend_id = _legend_id_for_row(row_idx)
                        show_legend = (col_idx == 1 and metric_idx == 0)

                        fig.add_trace(
                            go.Scatter(
                                x=xvals,
                                y=yvals,
                                mode="lines",
                                name=legend_name if show_legend else trace_name,
                                line=dict(color=color, dash=line_dash, width=2),
                                legend=legend_id,
                                legendgroup=f"{row_idx}_{unit}_{run_label}",
                                showlegend=show_legend,
                                hovertemplate=f"<b>{trace_name}</b><br>Time: %{{x:.2f}}s<br>Value: %{{y:.4f}}<extra></extra>",
                            ),
                            row=row_idx,
                            col=col_idx,
                        )

                        if show_legend:
                            row_legend_counts[row_idx] += 1

    legend_layout = _build_row_legend_layout(fig=fig, n_rows=len(cycles), n_cols=len(pulses), x_pos=1.02)
    fig_height = _dynamic_height_from_legend_counts(row_legend_counts, len(cycles), base_per_row=320, top_bottom_extra=250)

    fig.update_layout(
        title=plot_title,
        height=fig_height,
        hovermode="x unified",
        updatemenus=[],
        margin=dict(t=250, b=80, l=80, r=320),
        showlegend=True,
        **legend_layout,
    )

    for row in range(1, len(cycles) + 1):
        for col in range(1, len(pulses) + 1):
            fig.update_xaxes(title_text="Time (s)" if row == len(cycles) else None, row=row, col=col)
            fig.update_yaxes(title_text=y_axis_title if col == 1 else None, row=row, col=col)

    return fig


def create_poly_dashboard(df: pd.DataFrame) -> go.Figure:
    """Create Poly (Power1_W, RealImp_Ohm, ImgImp_Ohm) cycle-first dashboard.
    
    Args:
        df: DataFrame with columns: cycle, unit_id, run_label, time_s, Power1_W, RealImp_Ohm, ImgImp_Ohm
    
    Returns:
        Plotly Figure
    """
    return create_cycle_first_dashboard(
        df,
        metric_cols=["Power1_W", "RealImp_Ohm", "ImgImp_Ohm"],
        plot_title="Poly Analysis - Cycle-First Dashboard",
        y_axis_title="Metric Value",
    )


def create_log_dashboard(df: pd.DataFrame) -> go.Figure:
    """Create Log (Fpow, Rpow, Delta) dashboard with 2 pulses side-by-side per cycle.
    
    Layout: Each row = cycle, columns = pulses (1 and 2).
    
    Args:
        df: DataFrame with columns: cycle, unit_id, run_label, time_s, pulse, Fpow, Rpow, Delta
    
    Returns:
        Plotly Figure
    """
    # Add pulse column if not present (infer from time reset)
    if "pulse" not in df.columns:
        df = df.copy()
        df["pulse"] = 1
        for (unit, cycle, run) in df.groupby(["unit_id", "cycle", "run_label"]).groups:
            group = df[(df["unit_id"] == unit) & (df["cycle"] == cycle) & (df["run_label"] == run)]
            if len(group) > 1:
                # Detect pulse boundary: sharp drop in time_s
                time_diffs = group["time_s"].diff()
                pulse_boundaries = time_diffs[time_diffs < 0].index
                for boundary_idx in pulse_boundaries:
                    mask = (df["unit_id"] == unit) & (df["cycle"] == cycle) & (df["run_label"] == run) & (df.index >= boundary_idx)
                    df.loc[mask, "pulse"] = 2
    
    return create_cycle_first_dashboard_dual_column(
        df,
        metric_cols=["Fpow", "Rpow", "Delta"],
        plot_title="Log Analysis - Pulse-by-Pulse Dashboard",
        pulse_col="pulse",
        y_axis_title="Power (W)",
    )


def create_rfb_power_dashboard(df: pd.DataFrame) -> go.Figure:
    """Create RFB Power cycle-first dashboard.
    
    Args:
        df: DataFrame with columns: cycle, unit_id, run_label, time_s, Power
    
    Returns:
        Plotly Figure
    """
    return create_cycle_first_dashboard(
        df,
        metric_cols=["Power"],
        plot_title="RFB Power - Cycle-First Dashboard",
        y_axis_title="Power (W)",
    )


def create_impedance_dashboard(df: pd.DataFrame) -> go.Figure:
    """Create Impedance Scan frequency-response dashboard with dual axes.
    
    Unlike RFB/Poly/Log data, impedance scans are single measurements (not cycles).
    This creates one subplot per unit with:
      - Left Y-axis: Magnitude (absolute impedance, Ω)
      - Right Y-axis: Phase angle (degrees)
      - X-axis: Frequency (Hz)
    
    Original and retest scans for the same unit are overlayed with distinct colors.
    
    Args:
        df: DataFrame with columns: unit_id, run_label, freq_hz, 
                                     real_ohm, imag_ohm, abs_ohm
            (cycle column will be ignored if present)
    
    Returns:
        Plotly Figure with subplots (one per unit)
    """
    import numpy as np
    
    # Calculate phase angle (in degrees) from real and imaginary impedance
    df = df.copy()
    df["phase_deg"] = np.degrees(np.arctan2(df["imag_ohm"], df["real_ohm"]))
    
    units = sorted(df["unit_id"].unique())
    n_units = len(units)
    
    if n_units == 0:
        return go.Figure().add_annotation(text="No impedance data to display")
    
    # Create subplots: one row per unit, single column
    fig = make_subplots(
        rows=n_units,
        cols=1,
        subplot_titles=[f"Unit {u}" for u in units],
        specs=[[{"secondary_y": True}] for _ in range(n_units)],
        vertical_spacing=0.12,
    )
    
    # Color palette for runs (original vs retests)
    run_colors = {
        "impedance": "rgb(31, 119, 180)",        # solid blue for original
    }
    # Additional colors for retests
    retest_colors = [
        "rgb(255, 127, 14)",      # orange
        "rgb(44, 160, 44)",       # green
        "rgb(214, 39, 40)",       # red
        "rgb(148, 103, 189)",     # purple
        "rgb(140, 86, 75)",       # brown
    ]
    
    retest_idx = 0
    for unit in units:
        unit_data = df[df["unit_id"] == unit]
        runs = sorted(unit_data["run_label"].unique())
        
        row_idx = units.index(unit) + 1
        
        for run_idx, run_label in enumerate(runs):
            run_data = unit_data[unit_data["run_label"] == run_label]
            run_data = run_data.sort_values("freq_hz")
            
            # Determine color and line style
            if run_label == "impedance":
                color = run_colors["impedance"]
                dash = "solid"
            else:
                # Retest scan
                color = retest_colors[retest_idx % len(retest_colors)]
                dash = "dash"
                retest_idx += 1
            
            # Magnitude trace (left y-axis)
            fig.add_trace(
                go.Scatter(
                    x=run_data["freq_hz"],
                    y=run_data["abs_ohm"],
                    mode="lines",
                    name=run_label,
                    line=dict(color=color, dash=dash, width=2.5),
                    legendgroup=f"{unit}_{run_label}",
                    showlegend=True,
                    hovertemplate=(
                        f"<b>{run_label}</b><br>"
                        "Freq: %{x:.3e} Hz<br>"
                        "Magnitude: %{y:.2f} Ω<extra></extra>"
                    ),
                ),
                row=row_idx,
                col=1,
                secondary_y=False,
            )
            
            # Phase trace (right y-axis)
            fig.add_trace(
                go.Scatter(
                    x=run_data["freq_hz"],
                    y=run_data["phase_deg"],
                    mode="lines",
                    name="",
                    line=dict(color=color, dash=dash, width=2.5),
                    legendgroup=f"{unit}_{run_label}",
                    showlegend=False,
                    hovertemplate=(
                        f"<b>{run_label} (Phase)</b><br>"
                        "Freq: %{x:.3e} Hz<br>"
                        "Phase: %{y:.1f}°<extra></extra>"
                    ),
                ),
                row=row_idx,
                col=1,
                secondary_y=True,
            )
    
    # Update layout
    run_idx = 0
    for run_label in sorted(df["run_label"].unique()):
        run_idx += 1
    
    # Calculate dynamic height based on number of units
    height = max(400, 300 * n_units + 150)
    
    fig.update_layout(
        title_text="Impedance Frequency Response Analysis",
        height=height,
        hovermode="x unified",
        margin=dict(t=150, b=100, l=100, r=100),
        font=dict(size=11),
    )
    
    # Update all x-axes
    for i in range(1, n_units + 1):
        fig.update_xaxes(
            title_text="Frequency (Hz)" if i == n_units else None,
            type="log",  # Log scale for frequency
            row=i,
            col=1,
        )
    
    # Update left y-axes (magnitude)
    for i in range(1, n_units + 1):
        fig.update_yaxes(
            title_text="Magnitude (Ω)",
            row=i,
            col=1,
            secondary_y=False,
        )
    
    # Update right y-axes (phase)
    for i in range(1, n_units + 1):
        fig.update_yaxes(
            title_text="Phase (degrees)",
            row=i,
            col=1,
            secondary_y=True,
        )
    
    return fig
