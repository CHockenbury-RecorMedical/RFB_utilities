import pandas as pd

# Verification: Manually check lot M5010
df = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\unit_summary.csv')
df['earliest_test_time'] = pd.to_datetime(df['earliest_test_time'], errors='coerce')
df['artifact_earliest_timestamp'] = pd.to_datetime(df['artifact_earliest_timestamp'], errors='coerce')
df['artifact_latest_timestamp'] = pd.to_datetime(df['artifact_latest_timestamp'], errors='coerce')

print("=" * 100)
print("VERIFICATION: LOT M5010")
print("=" * 100)

all_m5010 = df[df['lot'] == 'M5010']
print(f"Total units in M5010: {len(all_m5010)}")

# Single test units
single = all_m5010[(all_m5010['multi_test_flag'] != True) & (all_m5010['artifact_multi_timestamp_flag'] != True) & (all_m5010['has_hru_in_compiled_dataset'] == True)]
print(f"Single-test units: {len(single)}")
print(f"  Earliest initial: {single['earliest_test_time'].min()}")
print(f"  Latest initial: {single['earliest_test_time'].max()}")
print(f"  SNs: {single['sn6'].min()} → {single['sn6'].max()}")

# Retested units
retested = all_m5010[(all_m5010['multi_test_flag'] == True) | (all_m5010['artifact_multi_timestamp_flag'] == True)]
print(f"\nRetested units: {len(retested)}")
print(retested[['sn6', 'multi_test_flag', 'artifact_multi_timestamp_flag', 'artifact_earliest_timestamp', 'artifact_latest_timestamp']])

if len(retested) > 0:
    retested['retest_earliest'] = retested['artifact_earliest_timestamp'].fillna(retested['earliest_test_time'])
    print(f"\n  Earliest retest: {retested['retest_earliest'].min()}")
    print(f"  Latest retest: {retested['artifact_latest_timestamp'].max()}")
    print(f"  SNs involved: {retested['sn6'].unique().tolist()}")

print("\n" + "=" * 100)
print("VERIFICATION: LOT M4933 (Multi-retest, December retests)")
print("=" * 100)

all_m4933 = df[df['lot'] == 'M4933']
print(f"Total units in M4933: {len(all_m4933)}")

# Single test units
single = all_m4933[(all_m4933['multi_test_flag'] != True) & (all_m4933['artifact_multi_timestamp_flag'] != True) & (all_m4933['has_hru_in_compiled_dataset'] == True)]
print(f"Single-test units: {len(single)}")
print(f"  Initial window: {single['earliest_test_time'].min()} → {single['earliest_test_time'].max()}")

# Retested units
retested = all_m4933[(all_m4933['multi_test_flag'] == True) | (all_m4933['artifact_multi_timestamp_flag'] == True)]
print(f"\nRetested units: {len(retested)}")
print(retested[['sn6', 'artifact_earliest_timestamp', 'artifact_latest_timestamp']])

if len(retested) > 0:
    print(f"  Retest window: {retested['artifact_earliest_timestamp'].min()} → {retested['artifact_latest_timestamp'].max()}")
