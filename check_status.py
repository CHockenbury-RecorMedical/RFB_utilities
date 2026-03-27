import pandas as pd

df = pd.read_csv('reference/Transducer data 02-05-2026.csv')

print('Sample data with rejection info:')
status_df = df[['Lot Number', 'Serial Number', 'Status', 'Reject Code']].dropna(subset=['Status'])
print(status_df.head(10))

print(f'\nTotal units: {len(df)}')
print(f'Units with status: {df["Status"].notna().sum()}')
print(f'Units with reject code: {df["Reject Code"].notna().sum()}')
print(f'\nStatus value counts:')
print(df["Status"].value_counts(dropna=False))
