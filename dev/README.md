# dev/ — Debug & Verification Scripts

This folder is the home for one-off debugging, verification, and exploration
scripts that are **not part of the production pipeline**.

## What belongs here

Scripts that were written to investigate a specific issue, verify an
intermediate result, or explore the data structure.  They are not imported by
any production code and are safe to run in isolation.

## Scripts to consider moving here from the repo root

| Script | Purpose |
|--------|---------|
| `check_hru_columns.py` | Inspect column names in HRU data files |
| `check_multitests.py` | Check for units with multiple test entries |
| `check_results.py` | Spot-check pipeline output values |
| `check_status.py` | Verify unit status flags in population file |
| `debug_population.py` | Debug population loading / filtering |
| `debug_sn.py` | Debug serial-number normalisation |
| `debug_times.py` | Debug timestamp parsing edge cases |
| `explain_timeline.py` | Print a human-readable timeline for a unit |
| `lot_detailed_timeline.py` | Detailed timeline view per lot |
| `lot_timeline.py` | Compact timeline view per lot |
| `verify_detailed.py` | Detailed result verification |
| `verify_timeline.py` | Verify timeline output against expected |
| `verify_ur_in_summaries.py` | Verify UR values appear in summary files |
| `NEW_FEATURES_SUMMARY.py` | Ad-hoc feature demonstration script |

## How to run them

All scripts are standalone.  Run from the repo root:

```bash
python dev/check_hru_columns.py
```

Or from the repo root with the current scripts still at the root level:

```bash
python check_hru_columns.py
```

## Important

Do **not** import from these scripts in production code.  If a utility
function from a dev script is needed more broadly, move it to
`scripts/rfb_core/` or `scripts/utilities/` instead.
