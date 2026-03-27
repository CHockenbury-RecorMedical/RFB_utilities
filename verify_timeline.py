import pandas as pd

# Load data
df = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\unit_summary.csv')
df['earliest_test_time'] = pd.to_datetime(df['earliest_test_time'], errors='coerce')

# Verification: Check lot M4831 manually
print("=" * 80)
print("VERIFICATION: Lot M4831")
print("=" * 80)
lot_data = df[(df['lot'] == 'M4831') & (df['multi_test_flag'] != True) & (df['artifact_multi_timestamp_flag'] != True) & (df['has_hru_in_compiled_dataset'] == True)]
print(f"Units in lot M4831 (single test only): {len(lot_data)}")
print(f"Earliest test time: {lot_data['earliest_test_time'].min()}")
print(f"Latest test time: {lot_data['earliest_test_time'].max()}")
print(f"SN with earliest test: {lot_data[lot_data['earliest_test_time'] == lot_data['earliest_test_time'].min()]['sn6'].iloc[0]}")
print(f"SN with latest test: {lot_data[lot_data['earliest_test_time'] == lot_data['earliest_test_time'].max()]['sn6'].iloc[0]}")

print("\n" + "=" * 80)
print("VERIFICATION: Lot M4910 (had retested units)")
print("=" * 80)
lot_m4910 = df[df['lot'] == 'M4910']
print(f"Total units in lot M4910: {len(lot_m4910)}")
retested = lot_m4910[(lot_m4910['multi_test_flag'] == True) | (lot_m4910['artifact_multi_timestamp_flag'] == True)]
print(f"Retested units in lot M4910: {len(retested)}")
print(f"Retested SNs: {retested['sn6'].tolist()}")

# After excluding retested
single_test = lot_m4910[(lot_m4910['multi_test_flag'] != True) & (lot_m4910['artifact_multi_timestamp_flag'] != True) & (lot_m4910['has_hru_in_compiled_dataset'] == True)]
print(f"\nSingle-test units: {len(single_test)}")
print(f"Earliest: {single_test['earliest_test_time'].min()}")
print(f"Latest: {single_test['earliest_test_time'].max()}")
print(f"SN earliest: {single_test[single_test['earliest_test_time'] == single_test['earliest_test_time'].min()]['sn6'].iloc[0]}")
print(f"SN latest: {single_test[single_test['earliest_test_time'] == single_test['earliest_test_time'].max()]['sn6'].iloc[0]}")

print("\n" + "=" * 80)
print("VERIFICATION: Lot M5010 (had many retested units)")
print("=" * 80)
lot_m5010 = df[df['lot'] == 'M5010']
print(f"Total units in lot M5010: {len(lot_m5010)}")
retested = lot_m5010[(lot_m5010['multi_test_flag'] == True) | (lot_m5010['artifact_multi_timestamp_flag'] == True)]
print(f"Retested units in lot M5010: {len(retested)}")
single_test = lot_m5010[(lot_m5010['multi_test_flag'] != True) & (lot_m5010['artifact_multi_timestamp_flag'] != True) & (lot_m5010['has_hru_in_compiled_dataset'] == True) & (lot_m5010['earliest_test_time'].notna())]
print(f"Single-test units with valid data: {len(single_test)}")
print(f"Earliest: {single_test['earliest_test_time'].min()}")
print(f"Latest: {single_test['earliest_test_time'].max()}")
print(f"SN earliest: {single_test[single_test['earliest_test_time'] == single_test['earliest_test_time'].min()]['sn6'].iloc[0]}")
print(f"SN latest: {single_test[single_test['earliest_test_time'] == single_test['earliest_test_time'].max()]['sn6'].iloc[0]}")

