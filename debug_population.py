import sys
sys.path.insert(0, 'scripts/data_processing')
from collect_hru_files import load_unit_population

df = load_unit_population()
print(f'Total rows: {len(df)}')
print(f'Rows with lot: {df["lot"].notna().sum()}')
print(f'Rows with sn6: {df["sn6"].notna().sum()}')
print(f'Rows with both: {df[["lot","sn6"]].notna().all(axis=1).sum()}')
print('\nFirst 10 rows:')
print(df[['lot', 'sn6']].head(10))
