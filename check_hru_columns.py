import pandas as pd

df = pd.read_csv(r'O:\Transducers\Uniformity Scan Data\High Resolution Uniformity\xdcr_015004-03_10Apr2024124359.csv', nrows=1)

print("HRU CSV Columns:")
for i, col in enumerate(df.columns, 1):
    print(f"{i}. {col.strip()}")

print("\nSample data:")
for col in df.columns:
    val = df[col].iloc[0]
    print(f"{col.strip():30} = {val}")
