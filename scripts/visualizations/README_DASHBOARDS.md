# Dashboard Generation System

## Overview

The dashboard generation system provides **shared, reusable dashboard creation functions** used across multiple visualization scripts. This ensures that dashboard improvements and bug fixes are automatically synced across all scripts using them.

## Key Components

### `dashboard_generators.py` (Shared Module)

Contains the core dashboard generation logic:

- **`create_cycle_first_dashboard()`** - Base function that creates a cycle-first layout with:
  - Independent unit and run filter buttons
  - Multiple metrics per trace (solid/dash/dot line styles)
  - Consistent color mapping across all scripts

- **`create_poly_dashboard(df)`** - Generates Poly (Power1, RealImp, ImgImp) dashboard
- **`create_log_dashboard(df)`** - Generates Log (Fpow, Rpow, Delta) dashboard  
- **`create_rfb_power_dashboard(df)`** - Generates RFB Power dashboard

### `unified_dashboard.py` (Tabbed Dashboard)

Consolidates all three dashboards into a single HTML file with tabs:
- Imports shared dashboard functions from `dashboard_generators.py`
- Loads data from all three sources (Log, Poly, RFB)
- Creates individual dashboards using shared functions
- Embeds dashboards in tabs for side-by-side exploration

## Data Requirements

Each dashboard expects a DataFrame with these columns:

```python
cycle          # int: cycle number (1, 2, 3, ...)
unit_id        # str: transducer unit identifier (e.g., "043108")
run_label      # str: run identifier (e.g., "debug_run1")
time_s         # float: time in seconds
[metric_cols]  # float: measurement values (Power1, Fpow, etc.)
```

### Poly Dashboard
Expects: `Power1_W`, `RealImp_Ohm`, `ImgImp_Ohm` columns

### Log Dashboard
Expects: `Fpow`, `Rpow`, `Delta` columns

### RFB Power Dashboard
Expects: `Power` column

## Usage

### Using Shared Dashboards

```python
from dashboard_generators import create_poly_dashboard, create_log_dashboard, create_rfb_power_dashboard

# Load your data
df_poly = load_poly_data(...)  # Must have required columns

# Create dashboard
fig = create_poly_dashboard(df_poly)

# Export to HTML
fig.write_html("my_dashboard.html")
```

### Running Unified Dashboard

```bash
python unified_dashboard.py
```

Output: Creates `O:\...\graphs_unified\unified_dashboard.html` with all three dashboards in tabs.

## Benefits of Shared Architecture

✅ **Consistency** - All scripts use identical dashboard generation logic  
✅ **Maintainability** - Bug fixes or improvements automatically propagate  
✅ **Single Source of Truth** - Dashboard code centralized in `dashboard_generators.py`  
✅ **Extensibility** - Easy to add new dashboard types  
✅ **Quality** - Reduces code duplication and associated bugs  

## Future Scripts Using This System

When creating new visualization scripts, import the shared dashboard generators:

```python
from dashboard_generators import create_poly_dashboard

# Load data...
fig = create_poly_dashboard(df)
# Export...
```

This ensures your visualization stays in sync with other scripts.

## Filter Button Behavior

Each dashboard includes two independent filter button sets:

1. **Unit Filters** - Show/hide specific transducer units
2. **Run Filters** - Show/hide specific test runs

Filters work together:
- Select Unit 043108 → see only data from that unit across all runs
- Select debug_run1 → see only that run across all units
- Combine both → see intersection of selected unit AND run

## Line Style Convention

When multiple metrics are displayed on the same plot:
- **Solid** - First metric
- **Dashed** - Second metric
- **Dotted** - Third metric

This allows visual distinction when overlaying multiple measurements.

## Integration with Data Processing Pipeline

```
Raw Files → consolidate_test_runs.py → Staging (CSV/LOG/RFB)
                                              ↓
                                     load_*_data() functions
                                              ↓
                                        Aligned DataFrames
                                              ↓
                                    dashboard_generators.py
                                              ↓
                                        Plotly Figures
                                              ↓
                                    unified_dashboard.py
                                              ↓
                                        HTML Output
```

## Modifying Dashboards

To make dashboard improvements that affect all scripts:

1. Edit `create_cycle_first_dashboard()` in `dashboard_generators.py`
2. Changes automatically appear in all scripts using it
3. Test with `python unified_dashboard.py` to verify all three dashboard types work

## Troubleshooting

**Plots not visible:**
- Ensure DataFrame has required columns
- Check that cycle, unit_id, run_label are strings/ints (not NaN)
- Verify filter buttons can narrow visibility

**Filter buttons not working:**
- Check that trace metadata (trace_units, trace_runs) populated correctly
- Ensure visibility arrays have correct length

**Missing metrics:**
- Verify column names match exactly (case-sensitive)
- Log missing columns during data loading
