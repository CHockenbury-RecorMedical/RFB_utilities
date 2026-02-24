# RFB Utilities - AI Coding Guidelines

## Project Overview
This repository contains Jupyter notebooks for analyzing Recor Flow Bypass (RFB) transducer efficiency testing data. Notebooks process raw sensor data from CSV and RFB files, perform statistical analysis, and generate interactive visualizations.

## Key Libraries & Dependencies
- **pandas**: Data manipulation and CSV processing
- **numpy**: Numerical computations and linear regression
- **plotly**: Interactive data visualizations (use `plotly.graph_objects` and `plotly.subplots`)

Install via: `pip install pandas numpy plotly`

## Data Sources & Formats
- **CSV Files**: Sensor data with columns like `Time`, `Temperature`, `Voltage`, `Weight`, `Power`, `State`
- **RFB Files**: Text files with `[Raw Data]` section containing tab-separated sensor readings
- **File Naming**: CSV files are exactly 10 characters (e.g., `file.csv`), RFB files follow `SN-run.RFB` pattern (e.g., `120161-1.RFB`)

## Common Patterns
- Parse raw data into pandas DataFrames using custom functions (see `read_sensor_data()` in `RFB_raw_plot_v3.ipynb`)
- Group data by `SN` (serial number) and `target` for analysis
- Perform linear fits using `np.polyfit()` for power vs height relationships
- Create subplots with `make_subplots()` for multi-metric comparisons
- Save analysis results to Excel using `df.to_excel()`

## Directory Structure & Paths
- Update hardcoded paths like `r'O:\Transducers\...'` to your local data directories
- Output reports saved to `r'O:\Operations\Christian\RFB_utilities'` or similar

## Workflow Tips
- Run notebooks cell-by-cell in VS Code for iterative development
- Use `os.walk()` to recursively scan directories for data files
- Validate file metadata (creation/modified dates) as shown in `prod_RFB_data_mining.ipynb`
- Handle parsing errors gracefully with try/except blocks

## Example Code Structure
```python
# Load and process data
df = pd.read_csv('path/to/data.csv')
grouped = df.groupby(['SN', 'target'])

# Analysis
for (sn, target), group in grouped:
    slope, intercept = np.polyfit(group['Ht'], group['Power'], 1)
    # ... visualization code
```

Reference notebooks: `summary_data_fit.ipynb` (linear regression), `prod_rfb_temperature.ipynb` (multi-file aggregation)