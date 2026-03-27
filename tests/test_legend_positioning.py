#!/usr/bin/env python3
"""Validate dynamic per-row legend placement against subplot row domains.

Usage:
    python tests/test_legend_positioning.py
"""

from __future__ import annotations

import sys
import importlib.util
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
VIS_DIR = ROOT / "scripts" / "visualizations"

spec = importlib.util.spec_from_file_location("dashboard_generators", VIS_DIR / "dashboard_generators.py")
if spec is None or spec.loader is None:
    raise RuntimeError("Unable to load dashboard_generators module")

dashboard_generators = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dashboard_generators)

create_cycle_first_dashboard = dashboard_generators.create_cycle_first_dashboard
create_cycle_first_dashboard_dual_column = dashboard_generators.create_cycle_first_dashboard_dual_column


def _legend_id_for_row(row_idx: int) -> str:
    return "legend" if row_idx == 1 else f"legend{row_idx}"


def _check_figure(fig, n_rows: int, n_cols: int, label: str) -> bool:
    ok = True
    print(f"\n{label}")
    print("-" * len(label))

    for row_idx in range(1, n_rows + 1):
        axis_index = (row_idx - 1) * n_cols + 1
        yaxis_key = "yaxis" if axis_index == 1 else f"yaxis{axis_index}"
        yaxis_obj = getattr(fig.layout, yaxis_key)
        y0, y1 = yaxis_obj.domain

        legend_key = _legend_id_for_row(row_idx)
        legend_obj = getattr(fig.layout, legend_key)
        y_legend = legend_obj.y

        in_row = (y0 <= y_legend <= y1)
        marker = "✓" if in_row else "✗"
        print(
            f"row {row_idx}: {legend_key:7} y={y_legend:.6f}, "
            f"row_domain=[{y0:.6f}, {y1:.6f}] {marker}"
        )
        if not in_row:
            ok = False

    return ok


def main() -> int:
    # Synthetic data (3 cycles, 2 runs, 2 units) to validate spacing logic
    rows = []
    for cycle in [1, 2, 3]:
        for unit in ["U1", "U2"]:
            for run in ["runA", "runB"]:
                for t in [0.0, 0.5, 1.0]:
                    rows.append(
                        {
                            "cycle": cycle,
                            "unit_id": unit,
                            "run_label": run,
                            "time_s": t,
                            "Power1_W": 10 + cycle + t,
                            "RealImp_Ohm": 20 + cycle + t,
                            "ImgImp_Ohm": 30 + cycle + t,
                            "pulse": 1 if t < 0.75 else 2,
                            "Fpow": 40 + cycle + t,
                            "Rpow": 5 + t,
                            "Delta": 35 + cycle + t,
                        }
                    )

    df = pd.DataFrame(rows)

    fig_single = create_cycle_first_dashboard(
        df,
        metric_cols=["Power1_W", "RealImp_Ohm", "ImgImp_Ohm"],
        plot_title="Legend Test Single",
    )
    ok_single = _check_figure(fig_single, n_rows=3, n_cols=1, label="Single-column cycle-first")

    fig_dual = create_cycle_first_dashboard_dual_column(
        df,
        metric_cols=["Fpow", "Rpow", "Delta"],
        plot_title="Legend Test Dual",
        pulse_col="pulse",
        y_axis_title="Value",
    )
    ok_dual = _check_figure(fig_dual, n_rows=3, n_cols=2, label="Dual-column cycle-first")

    all_ok = ok_single and ok_dual
    print("\nResult:", "PASS" if all_ok else "FAIL")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
