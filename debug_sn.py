import pandas as pd
import re

df = pd.read_csv(r'reference\Transducer data 02-05-2026.csv', nrows=10)
print('Raw serial numbers:')
print(df['Serial Number'].tolist())
print('\nSerial number types:')
for sn in df['Serial Number'].head():
    print(f'{sn} -> {type(sn)} -> len={len(str(sn))}')

# Test the normalize_sn6 function
SN6_PATTERN = re.compile(r"(?<!\d)(\d{6})(?!\d)")

def normalize_sn6(val):
    if pd.isna(val):
        return None
    s = str(val).strip()
    m = SN6_PATTERN.search(s)
    if m:
        return m.group(1)
    return None

print('\nNormalization results:')
for sn in df['Serial Number'].head():
    result = normalize_sn6(sn)
    print(f'{sn} -> {result}')
