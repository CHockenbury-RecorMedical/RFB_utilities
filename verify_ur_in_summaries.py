import pandas as pd

print("=" * 100)
print("UPDATED OUTPUTS: UR & PRODUCT CLASSIFICATION NOW IN UNIT SUMMARIES")
print("=" * 100)

unit_summary = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\unit_summary.csv')
chrono = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\chronological_units.csv')

print(f"\nunit_summary.csv:")
print(f"  Total rows: {len(unit_summary)}")
print(f"  Rows with UR values: {unit_summary['ur_value'].notna().sum()}")
print(f"  Rows with product_type: {unit_summary['product_type'].notna().sum()}")

print(f"\nchronological_units.csv:")
print(f"  Total rows: {len(chrono)}")
print(f"  Rows with UR values: {chrono['ur_value'].notna().sum()}")
print(f"  Rows with product_type: {chrono['product_type'].notna().sum()}")

print("\n" + "=" * 100)
print("SAMPLE: First unit in each output with UR data")
print("=" * 100)

print("\nunit_summary - Sample row with UR:")
sample = unit_summary[unit_summary['ur_value'].notna()].iloc[0]
print(f"  Lot: {sample['lot']}")
print(f"  SN: {sample['sn6']}")
print(f"  UR Value: {sample['ur_value']}")
print(f"  Product Type: {sample['product_type']}")
print(f"  Product Description: {sample['product_description']}")
print(f"  Test Time: {sample['earliest_test_time']}")

print("\nchronological_units - Same data in chronological order:")
sample_chrono = chrono[chrono['ur_value'].notna()].iloc[0]
print(f"  Lot: {sample_chrono['lot']}")
print(f"  SN: {sample_chrono['sn6']}")
print(f"  UR Value: {sample_chrono['ur_value']}")
print(f"  Product Type: {sample_chrono['product_type']}")
print(f"  Test Time: {sample_chrono['earliest_test_time']}")

print("\n" + "=" * 100)
print("NEW COLUMNS AVAILABLE FOR REJECT ANALYSIS")
print("=" * 100)
print("""
In both unit_summary.csv and chronological_units.csv:

✓ ur_value
  └─ Uniformity Rating extracted from HRU CSV files
  └─ Numeric value (e.g., 0.628, 0.812)
  └─ NULL if no CSV file found or not yet scanned

✓ product_type
  └─ SBA-0011 or SBA-0052 from MRB file
  └─ NULL if lot not in MRB file

✓ product_description
  └─ Full product description (e.g., "TRANSDUCER ASSEMBLY, 6MM")
  └─ NULL if lot not in MRB file

USAGE:
------
1. Open unit_summary.csv or chronological_units.csv in Excel
2. Filter for your reject SNs using the sn6 column
3. See UR value for each reject
4. See product type to identify pattern (SBA-0011 vs SBA-0052)
5. Sort by UR value to see if rejects have lower ratings
6. Group by product_type to see failure rates by product
""")

print("=" * 100)
