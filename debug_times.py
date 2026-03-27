import pandas as pd

df = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\unit_summary.csv')

# Check data types
print("Column data types:")
print(df[['earliest_test_time', 'latest_test_time']].dtypes)
print()

# Check M5010 specifically
lot_m5010 = df[df['lot'] == 'M5010']
single_test = lot_m5010[(lot_m5010['multi_test_flag'] != True) & (lot_m5010['artifact_multi_timestamp_flag'] != True)]

print("M5010 single-test units:")
print(single_test[['sn6', 'earliest_test_time', 'has_hru_in_compiled_dataset']].head(20))
print()
print(f"NaN values in earliest_test_time: {single_test['earliest_test_time'].isna().sum()}")

# Filter out NaN
valid = single_test[single_test['earliest_test_time'].notna()]
print(f"Valid earliest_test_time values: {len(valid)}")
print(valid[['sn6', 'earliest_test_time']].sort_values('earliest_test_time').head())
