print("""
════════════════════════════════════════════════════════════════════════════════════════════════
NEW FUNCTIONALITY ADDED TO collect_hru_files.py
════════════════════════════════════════════════════════════════════════════════════════════════

FEATURE 1: UR VALUE EXTRACTION
─────────────────────────────────────────────────────────────────────────────────────────────────
• Extracts "UR" (Uniformity Rating) from each HRU CSV test file
• Column in artifact_manifest.csv: ur_value
• Format: Numeric value (e.g., 0.824)
• Verification: Only extracted if file copy was successful (verify_status != "not_verified")
• Use case: Correlate UR values with rejects identified from handwritten LHR logs

Example:
  Lot M4831, SN 38175, UR = 0.824 ✓


FEATURE 2: PRODUCT TYPE CLASSIFICATION
─────────────────────────────────────────────────────────────────────────────────────────────────
• Loads lot-to-product mapping from NCMR-1026_Lots_in_MRB.xlsx
• Columns in artifact_manifest.csv:
  - product_type: SBA-0011 or SBA-0052 (from Item Number in MRB file)
  - product_description: Full description text (from Description column)
  
• Lookup method: Matches lot from artifact file to lot in MRB file
• Handles missing MRB entries gracefully (will be NULL in CSV)

Example:
  Lot M4831 → SBA-0011, "TRANSDUCER ASSEMBLY, 6MM"
  Lot M4845 → SBA-0011, "TRANSDUCER ASSEMBLY, 6MM"


FEATURE 3: REJECT MATCHING PREPARATION
─────────────────────────────────────────────────────────────────────────────────────────────────
With these new columns, you can now:

1. Parse your handwritten LHR logs to identify reject SNs
2. Cross-reference them against artifact_manifest.csv:
   - Filter by SN (sn6 column)
   - See UR value for that SN
   - See product type (SBA-0011 vs SBA-0052)
   - See which lot it came from

3. Statistical analysis:
   - Average UR by product type
   - UR distribution by lot
   - Failure rate by lot/product combination


════════════════════════════════════════════════════════════════════════════════════════════════
COLUMN REFERENCE (artifact_manifest.csv)
════════════════════════════════════════════════════════════════════════════════════════════════

Original Columns (unchanged):
  • lot, sn6: Unit identifiers
  • parsed_timestamp_token, parsed_timestamp_iso: Test timestamp from filename
  • extension: .mat, .pdf, or .csv
  • source_full_path: Original file location
  • destination_full_path: Where it was copied to (DRY_RUN mode shows where it would go)
  • file_size_bytes: Size verification
  • copy_status: skipped_dry_run, copied, error
  • verification_status: size_match, size_mismatch, not_run

NEW Columns (for reject matching):
  ✓ ur_value: Uniformity Rating extracted from CSV (e.g., "0.824")
  ✓ product_type: SBA-0011 or SBA-0052 from MRB file
  ✓ product_description: Full product description from MRB file


════════════════════════════════════════════════════════════════════════════════════════════════
WORKFLOW FOR REJECT ANALYSIS
════════════════════════════════════════════════════════════════════════════════════════════════

Step 1: Parse handwritten LHR reject logs
  → Extract reject SN list (e.g., 38175, 38180, 39514, ...)

Step 2: Run collect_hru_files.py with DRY_RUN = False to generate manifest
  → Copies all HRU files and extracts UR values

Step 3: Load artifact_manifest.csv into Excel or Python
  
Step 4: Filter for your reject SNs
  Example (Excel): =IF(MATCH(sn6, reject_list, 0), "REJECT", "PASS")

Step 5: Analyze patterns
  • Are all rejects the same product type?
  • Do rejects have lower UR values?
  • Which lots have highest reject rates?
  • Are retested units also in reject list?

════════════════════════════════════════════════════════════════════════════════════════════════
EXAMPLE OUTPUT ROW
════════════════════════════════════════════════════════════════════════════════════════════════

Lot: M4831
SN: 038175
UR: 0.824
Product Type: SBA-0011
Product Description: TRANSDUCER ASSEMBLY, 6MM
Test Time: 2025-05-05 11:01:00
File: xdcr_038175_10Apr2024124359.csv

════════════════════════════════════════════════════════════════════════════════════════════════
""")
