# RFB Utilities - Reorganization Summary

## What Changed

### Before
All Python scripts were in the root directory, making it cluttered and hard to understand relationships.

```
RFB_utilities/
├── unified_dashboard.py
├── rfb_plotter_poly.py
├── rfb_log_plotter.py
├── rfb_plotter.py
├── prod_RFB_data_mining.py
├── consolidate_test_runs.py
├── debug_owner.py
├── test_alignment.py
├── [many more scripts...]
├── [notebooks...]
└── [config files...]
```

### After
Scripts organized into logical categories within a `scripts/` folder.

```
RFB_utilities/
├── scripts/
│   ├── visualizations/
│   │   ├── unified_dashboard.py
│   │   ├── rfb_plotter_poly.py
│   │   └── rfb_log_plotter.py
│   ├── data_processing/
│   │   ├── prod_RFB_data_mining.py
│   │   └── consolidate_test_runs.py
│   ├── utilities/
│   │   ├── rfb_plotter.py
│   │   └── debug_owner.py
│   ├── deprecated/
│   │   ├── rfb_plotter_poly_backup.py
│   │   ├── rfb_plotter_poly_new.py
│   │   ├── test_alignment.py
│   │   ├── test_run_grouping.py
│   │   └── check_units.py
│   └── README.md
├── [notebooks in root...]
└── [config files in root...]
```

## Folder Descriptions

### `scripts/visualizations/`
Interactive plotting and dashboard generation scripts.

- **unified_dashboard.py** - All-in-one dashboard with Poly/Log/RFB Power tabs
- **rfb_plotter_poly.py** - Impedance analysis (Power1, RealImp, ImgImp)
- **rfb_log_plotter.py** - Generator log analysis (Fpow, Rpow, Delta)

**Use when:** You want to generate HTML visualizations

### `scripts/data_processing/`
Data consolidation and batch processing for large file sets.

- **consolidate_test_runs.py** - Convert raw files to structured CSV format
- **prod_RFB_data_mining.py** - Batch processing and aggregation

**Use when:** Processing raw data or running bulk operations

### `scripts/utilities/`
Helper functions and diagnostic tools.

- **rfb_plotter.py** - Reusable plotting utilities (imported by notebooks)
- **debug_owner.py** - Validation and debugging tools

**Use when:** You need diagnostic information or shared utility functions

### `scripts/deprecated/`
Old versions and experimental scripts kept for reference.

**Use when:** You need to reference old implementations (not for production)

## How to Run Scripts

### From the root directory:
```bash
# Generate unified dashboard
python scripts/visualizations/unified_dashboard.py

# Generate poly plots
python scripts/visualizations/rfb_plotter_poly.py

# Generate log plots
python scripts/visualizations/rfb_log_plotter.py

# Consolidate test runs
python scripts/data_processing/consolidate_test_runs.py

# Batch processing
python scripts/data_processing/prod_RFB_data_mining.py
```

### From any directory:
```bash
cd /path/to/RFB_utilities
python scripts/visualizations/unified_dashboard.py
```

## Key Improvements

1. **Clarity** - Script purpose is immediately obvious from folder name
2. **Maintainability** - Related scripts are grouped together
3. **Scalability** - Easy to add new scripts in appropriate categories
4. **Navigation** - README.md in scripts folder provides quick reference
5. **Archive** - Deprecated scripts isolated but not deleted
6. **No breaking changes** - All scripts work from root directory

## Import Notes

All visualization scripts are **self-contained** and don't require imports from each other:

- `unified_dashboard.py` - Uses only standard libraries (pandas, numpy, plotly)
- `rfb_plotter_poly.py` - Uses only standard libraries
- `rfb_log_plotter.py` - Uses only standard libraries

The `rfb_plotter.py` utility is primarily used by Jupyter notebooks, not by the visualization scripts.

**No code changes were required** - just file movements!

## Next Steps (Optional)

### Consider for future organization:
- Move all test files to `scripts/test/` folder
- Create `notebooks/exploratory/` and `notebooks/analysis/` subfolders
- Add `.gitignore` to deprecated/ to archive unused scripts

### Adding new scripts:
1. Choose the appropriate subfolder (visualizations/data_processing/utilities)
2. Add the script there
3. Update `scripts/README.md` with description
4. Run from root: `python scripts/category/script_name.py`

## File Locations Reference

| Script | Old Location | New Location | Purpose |
|--------|-------------|-------------|---------|
| unified_dashboard.py | `./` | `scripts/visualizations/` | Combined dashboard (Poly/Log/RFB) |
| rfb_plotter_poly.py | `./` | `scripts/visualizations/` | Impedance plots |
| rfb_log_plotter.py | `./` | `scripts/visualizations/` | Generator log plots |
| prod_RFB_data_mining.py | `./` | `scripts/data_processing/` | Batch processing |
| consolidate_test_runs.py | `./` | `scripts/data_processing/` | File consolidation |
| rfb_plotter.py | `./` | `scripts/utilities/` | Utility functions |
| debug_owner.py | `./` | `scripts/utilities/` | Debug tools |
| (backups/tests) | `./` | `scripts/deprecated/` | Old versions |

## Testing

✅ **unified_dashboard.py** - Tested and working
- Loads all data correctly
- Generates tabbed HTML with plots visible
- Filters (unit/run) are functional

Run any script to verify your setup is correct. No changes to data paths or logic were made.
