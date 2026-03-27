# NCMR-1026 Report Guide

## Overview
The `collect_hru_files.py` script generates a comprehensive reconciliation between the **unit population** (4,373 transducers from RFB master data), **compiled HRU test dataset** (18,028 test records across all units), and **artifact files** staged from the HRU source tree.

The pipeline produces **5 CSV reports** answering different questions:

---

## 1. **artifact_manifest.csv**
### Purpose
**One row per artifact file found on disk** (detailed file-level inventory)

### When to use
- **Quality assurance**: Verify all artifacts were copied successfully
- **Storage analysis**: Understand which units have multiple artifacts, file sizes, timestamps
- **Debugging**: Check parse status, copy errors, verification failures per file
- **Deduplication**: Identify duplicate artifact filenames with collision handling

### Key columns
- `lot`, `sn6`: Parsed metadata from filename
- `source_full_path`, `destination_full_path`: File locations
- `file_size_bytes`: Size in bytes
- `copy_status`: ("copied" | "skipped" | "error")
- `verification_status`: ("verified" | "collision" | "not_verified")
- `parse_status`: ("parsed" | "parse_error")
- `ur_value`, `frequency_mhz`, `integrated_power_w`, `mean_distance_mm`, `voltage_mv`, `sensitivity_mv_mpa`: HRU test metrics (CSV files only)
- `product_type`, `product_description`: Product classification from MRB mapping

### Example use cases
- "Which files failed to copy?" → Filter `copy_status == 'error'`
- "What's the total size of all PDF artifacts?" → Filter `extension == 'pdf'`, sum `file_size_bytes`
- "Which transducers have multiple test files?" → Group by `sn6`, count rows

---

## 2. **unit_summary.csv**
### Purpose
**One row per transducer (4,373 units)** - consolidated reconciliation of compiled HRU records + staged artifacts + metrics

### When to use
- **Primary reporting**: High-level unit status for management/quality review
- **Gap analysis**: Which units are missing test data or artifacts
- **Metrics analysis**: Understand UR value distribution, frequency, power, etc. across population
- **Retest identification**: Flag units tested multiple times with different results

### Key columns
- `lot`, `sn6`: Unit identification
- `has_hru_in_compiled_dataset`: Boolean, whether unit appears in ALL_UR_data.csv
- `earliest_test_time`, `latest_test_time`: Test window per unit
- `distinct_test_time_count`: How many unique test timestamps for this unit
- `multi_test_flag`: True if `distinct_test_time_count > 1` (tested multiple times)
- `staged_artifact_count`: How many files copied to destination for this unit
- `staged_has_mat`, `staged_has_pdf`, `staged_has_csv`: Boolean flags per file type
- `ur_value`, `frequency_mhz`, `integrated_power_w`, `mean_distance_mm`, `voltage_mv`, `sensitivity_mv_mpa`: HRU test metrics (from first artifact)
- `product_type`, `product_description`: Product classification

### Example use cases
- "How many units don't have any HRU test records?" → Count rows where `has_hru_in_compiled_dataset == False`
- "Which units were tested multiple times?" → Filter `multi_test_flag == True`
- "What's the UR distribution?" → Plot histogram of `ur_value`
- "Which lots have the lowest average frequency?" → Group by `lot`, calculate mean `frequency_mhz`

---

## 3. **chronological_units.csv**
### Purpose
**Identical to unit_summary.csv, but sorted by `earliest_test_time`** (oldest tests first)

### When to use
- **Timeline analysis**: See the order in which units were tested
- **Batch tracking**: Identify cohorts of units tested together in same time window
- **Trend analysis**: Did test metrics improve/degrade over time?
- **Production flow**: Which units are entering the next phase based on test completion

### Key columns
Same as **unit_summary.csv**

### Example use cases
- "Which 100 units were tested first?" → Take first 100 rows
- "Are there gaps in testing?" → Look for large time jumps between consecutive rows
- "Did we test units from each lot uniformly?" → Scatter plot lot vs. row_number

---

## 4. **exceptions.csv**
### Purpose
**Filtered view of problematic records** - quick focus on issues needing attention

### When to use
- **Rapid triage**: Find all units with missing data or parse failures
- **Error tracking**: Debug regex parsing issues, file access problems
- **Retest coordination**: Units flagged as `multi_test_flag == True`
- **Data quality**: Surface anomalies before downstream analysis

### Key columns
- All columns from **unit_summary.csv**, plus flags:
  - `has_issue`: Boolean flag (always True)
  - `issue_type`: One of:
    - `"no_compiled_hru_data"`: Unit not in ALL_UR_data.csv
    - `"parse_error"`: Filename regex failed
    - `"multi_test_flag"`: Unit tested multiple times
    - `"no_artifacts"`: Unit found in compiled data but no files staged

### Example use cases
- "How many units have parse errors?" → Count rows where `issue_type == 'parse_error'`
- "Which units need retest coordination?" → Filter `issue_type == 'multi_test_flag'`

---

## 5. **lot_test_timeline_details.csv**
### Purpose
**One row per lot (39 lots)** - aggregated lot-level test timeline with initial vs. retest phases separated

### When to use
- **Production planning**: When did each lot's initial test window occur?
- **Retest tracking**: Which lots have units that were retested? When?
- **Quality trends**: Compare initial vs. retest phase metrics
- **Capacity planning**: How many units per lot, spread across time

### Key columns
- `lot`: Lot ID (6 digits)
- `total_units_in_lot`: Count of transducers in this lot
- `compiled_test_records_count`: Total test records across all units in lot
- `initial_test_count`: Number of units with first test only (no retests)
- `retest_count`: Number of units tested multiple times
- `earliest_test_time_overall`: Oldest test in lot (any phase)
- `latest_test_time_overall`: Newest test in lot (any phase)
- `initial_phase_window_start`: Earliest first-test timestamp
- `initial_phase_window_end`: Latest first-test timestamp
- `retest_phase_window_start`: Earliest retest timestamp (if retests exist)
- `retest_phase_window_end`: Latest retest timestamp (if retests exist)
- `product_type`, `product_description`: Product classification from MRB

### Example use cases
- "Which lots have the most retests?" → Sort by `retest_count` descending
- "What's the typical initial test duration per lot?" → Calculate (`initial_phase_window_end` - `initial_phase_window_start`)
- "Which lots started testing first/last?" → Sort by `initial_phase_window_start`
- "How many total units across all lots?" → Sum `total_units_in_lot`

---

## Report Flow Diagram
```
Unit Population (4,373)         Compiled HRU Data (18,028 records)     Artifact Files (1,494 staged)
         ↓                                  ↓                                    ↓
         └──────────────────────────────────┼────────────────────────────────────┘
                                            ↓
                        collect_hru_files.py Reconciliation Pipeline
                        
                            ↙              ↓              ↖
                            
        artifact_manifest.csv      unit_summary.csv      lot_test_timeline_details.csv
        (1,494 rows)              (4,373 rows)          (39 rows)
        File-level inventory      Unit-level roll-up    Lot-level aggregation
        
                                    ↓              ↓
                    chronological_units.csv    exceptions.csv
                    (4,373 rows sorted)        (filtered issues only)
                    Timeline view              Problem triage
```

---

## Workflow Recommendations

### Initial Setup & Validation
1. Run with `DRY_RUN = True` to preview without copying
2. Review **exceptions.csv** for any parse errors or missing data
3. Validate regex is capturing all units → check `unit_summary.csv` row count

### Quality Assurance
1. Review **artifact_manifest.csv** for copy/verification errors
2. Check **unit_summary.csv** for:
   - Units with `has_hru_in_compiled_dataset == False` (not in test data)
   - Units with `multi_test_flag == True` (potential retests)
   - Metric distributions (UR, frequency, power outliers)

### Production Analysis
1. Use **chronological_units.csv** to understand test sequence and timeline
2. Use **lot_test_timeline_details.csv** for lot-level trend analysis
3. Use **exceptions.csv** to track units needing attention

### Downstream Integration
- **artifact_manifest.csv**: Feed into storage/archival systems
- **unit_summary.csv**: Primary input for dashboards and roll-ups
- **chronological_units.csv**: Timeline analysis and trend reports
- **lot_test_timeline_details.csv**: Production planning and retest coordination

---

## Data Integrity Notes

- **Multi-test units (35 units)**: Some transducers appear in compiled data with different test timestamps
  - These are flagged in **exceptions.csv** for investigation
  - Could indicate retesting, data entry errors, or multiple test iterations
  
- **Metrics aggregation**: When a unit has multiple artifact files, the first non-null value is taken
  - If unit has CSV (UR + 5 metrics) + PDF (no metrics), CSV values are preserved
  
- **Lot mapping**: If a lot is not found in NCMR-1026_Lots_in_MRB.xlsx, `product_type` and `product_description` will be `null`
  - Check **exceptions.csv** for lots missing product classification

---

Generated by: `collect_hru_files.py` v2.0+
Last updated: December 2024
