# Scripts Directory

Organized collection of Python scripts for RFB data processing and visualization.

## Directory Structure

```
scripts/
├── visualizations/          # Dashboard and plotting scripts
│   ├── unified_dashboard.py       # All-in-one dashboard with 3 tabs (Poly, Log, RFB Power)
│   ├── rfb_plotter_poly.py        # Impedance analysis plots (Power1, RealImp, ImgImp)
│   └── rfb_log_plotter.py         # Generator log plots (Fpow, Rpow, Delta)
├── data_processing/         # Data consolidation and batch processing
│   ├── prod_RFB_data_mining.py    # Batch processing for large file sets
│   └── consolidate_test_runs.py   # Consolidate raw files into structured CSVs
├── utilities/               # Helper modules and utilities
│   ├── rfb_plotter.py             # Shared plotting utilities (used by notebooks)
│   └── debug_owner.py             # Debugging and diagnostic tools
└── deprecated/              # Old versions and experimental scripts
    ├── rfb_plotter_poly_backup.py
    ├── rfb_plotter_poly_new.py
    ├── test_alignment.py
    ├── test_run_grouping.py
    └── check_units.py
```

## Quick Start

### Generate Unified Dashboard (All-in-One)
```bash
python scripts/visualizations/unified_dashboard.py
```
Creates a single interactive HTML file with tabs for Poly, Log, and RFB Power visualizations.
Output: `O:\Operations\Christian\NCMR-1044\M5118\staging\graphs_unified\unified_dashboard.html`

### Generate Individual Dashboards
```bash
# Impedance analysis
python scripts/visualizations/rfb_plotter_poly.py

# Generator logs
python scripts/visualizations/rfb_log_plotter.py
```

### Process Multiple Files
```bash
python scripts/data_processing/prod_RFB_data_mining.py
```
Batch processes many files and aggregates results.

### Consolidate Test Runs
```bash
python scripts/data_processing/consolidate_test_runs.py
```
Consolidates raw files into structured folders.

## Script Descriptions

### Visualizations

**unified_dashboard.py**
- **Purpose**: Single interactive dashboard combining 3 plot types
- **Features**: 
  - Tabbed interface (Poly / Log / RFB Power)
  - 3 cycle rows per tab (no data mixing)
  - Unit filter buttons (show all or specific unit)
  - Run filter buttons (show all or specific run)
  - Enhanced legends with run | unit | metric context
- **Input**: Staging directory with .csv, .log, and .RFB files
- **Output**: Single HTML file with full interactivity

**rfb_plotter_poly.py**
- **Purpose**: Impedance (Power1, RealImp, ImgImp) analysis
- **Features**:
  - Individual cycle plots with impedance vs time
  - Multi-cycle comparison plots
  - MATLAB .mat export support
  - Configurable pulse alignment
- **Input**: octiv_py.csv files from consolidate_test_runs.py
- **Output**: Interactive HTML plots and optional MATLAB files

**rfb_log_plotter.py**
- **Purpose**: Generator log analysis (Fpow, Rpow, Delta)
- **Features**:
  - Power and efficiency metrics visualization
  - Multi-cycle comparisons
  - Unit and run filtering
- **Input**: Consolidated .log files
- **Output**: Interactive HTML plots

### Data Processing

**prod_RFB_data_mining.py**
- Batch processing for large datasets
- Aggregates results from multiple files
- Exports to Excel for downstream analysis

**consolidate_test_runs.py**
- Converts raw RFB files to structured CSV format
- Named as: `{unit}_{source}_run{N}_cycle{M}.csv`
- Used as input for rfb_plotter_poly.py

### Utilities

**rfb_plotter.py**
- Shared helper functions for plotting
- Used by Jupyter notebooks for reusable code patterns
- Common data formatting and visualization utilities

**debug_owner.py**
- Diagnostic and debugging tools
- Unit/run validation
- Data integrity checking

## Data Flow

```
Raw Files (RFB, CSV, Log)
    ↓
consolidate_test_runs.py
    ↓
Structured CSVs & Logs
    ↓
rfb_plotter_poly.py  ─→  HTML plots
rfb_log_plotter.py   ─→  HTML plots
unified_dashboard.py ─→  Combined HTML with tabs
    ↓
prod_RFB_data_mining.py (batch processing)
    ↓
Excel aggregates
```

## Dependencies

Core:
- pandas (data manipulation)
- numpy (numerical operations)
- plotly (interactive visualizations)

Optional:
- scipy (for advanced analysis)
- scipy.io (for MATLAB export)

Install: `pip install pandas numpy plotly`

## File Input/Output

**Input Directory** (staging):
- `O:\Operations\Christian\NCMR-1044\M5118\staging`
- Contains: .RFB files, .csv files, .log files

**Output Directories** (auto-created):
- `graphs_unified/` - Unified dashboard HTML
- `graphs/` - Individual poly plots
- `graphs_log/` - Generator log plots
- `aggregates/` - Excel exports

## Configuration

Most scripts use:
- `DEFAULT_INPUT_DIR` - Points to staging directory
- `SAMPLE_RATE` - Data sampling rate (typically 100 Hz)
- `RUN_COLORS` - Color palette for visualization

Edit these constants in each script to customize behavior.

## Troubleshooting

**No data loaded?**
- Check that input directory contains expected files
- Verify file naming conventions match script expectations
- See debug_owner.py for validation tools

**Plots not displaying?**
- Use unified_dashboard.py which combines all features
- Check browser console for JavaScript errors
- Ensure stable network connection for CDN resources

**Encoding errors?**
- Scripts use UTF-8 encoding by default
- On Windows, ensure PowerShell terminal encoding is UTF-8

## Notes

- Visualization scripts share common color palettes and styling
- All three plot types use pulse alignment at 1.0W threshold
- Cycle isolation: each cycle is strictly separate in layouts
- Filter buttons allow independent unit and run selection
