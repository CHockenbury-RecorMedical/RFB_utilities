import pandas as pd

df = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\unit_summary.csv')

print("=" * 60)
print("VALIDATION SCAN RESULTS")
print("=" * 60)
print(f'Total units in population:     {len(df):,}')
print(f'Units WITH artifacts found:    {(df["staged_artifact_count"] > 0).sum():,}')
print(f'Units with NO artifacts:       {(df["staged_artifact_count"] == 0).sum():,}')
print()
print(f'Units missing .mat files:      {(df["staged_has_mat"] == False).sum():,}')
print(f'Units missing .pdf files:      {(df["staged_has_pdf"] == False).sum():,}')
print()
print(f'Units COMPLETE staging:        {(df["staging_status"] == "complete").sum():,}')
print(f'Units INCOMPLETE staging:      {(df["staging_status"] == "incomplete").sum():,}')
print("=" * 60)
