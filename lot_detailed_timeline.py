import pandas as pd

# Load data
df = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\unit_summary.csv')
df['earliest_test_time'] = pd.to_datetime(df['earliest_test_time'], errors='coerce')

# Separate single-test and retested units
single_test = df[(df['multi_test_flag'] != True) & 
                 (df['artifact_multi_timestamp_flag'] != True) & 
                 (df['has_hru_in_compiled_dataset'] == True) &
                 (df['earliest_test_time'].notna())].copy()

retested = df[(df['multi_test_flag'] == True) | 
              (df['artifact_multi_timestamp_flag'] == True)].copy()

# For retested units, use artifact earliest timestamp if available
retested['retest_earliest_time'] = retested['artifact_earliest_timestamp'].fillna(retested['earliest_test_time'])
retested['retest_earliest_time'] = pd.to_datetime(retested['retest_earliest_time'], errors='coerce')

print(f"Single-test units: {len(single_test)}")
print(f"Retested units: {len(retested)}")
print()

# Build comprehensive report
report = []

for lot in sorted(df['lot'].unique()):
    if pd.isna(lot):
        continue
    
    lot_single = single_test[single_test['lot'] == lot]
    lot_retested = retested[retested['lot'] == lot]
    
    # Initial testing metrics (from single-test units only)
    if len(lot_single) > 0:
        earliest_initial = lot_single['earliest_test_time'].min()
        latest_initial = lot_single['earliest_test_time'].max()
        earliest_initial_sn = lot_single[lot_single['earliest_test_time'] == earliest_initial]['sn6'].iloc[0]
        latest_initial_sn = lot_single[lot_single['earliest_test_time'] == latest_initial]['sn6'].iloc[0]
        initial_count = len(lot_single)
    else:
        earliest_initial = None
        latest_initial = None
        earliest_initial_sn = None
        latest_initial_sn = None
        initial_count = 0
    
    # Retest metrics (from units with multiple tests)
    if len(lot_retested) > 0:
        earliest_retest = lot_retested['retest_earliest_time'].min()
        latest_retest = lot_retested['artifact_latest_timestamp'].fillna(lot_retested['earliest_test_time']).max()
        latest_retest = pd.to_datetime(latest_retest, errors='coerce')
        
        # Find SNs for earliest and latest retest
        earliest_retest_mask = lot_retested['retest_earliest_time'] == earliest_retest
        earliest_retest_sn = lot_retested[earliest_retest_mask]['sn6'].iloc[0] if earliest_retest_mask.any() else None
        
        latest_retest_mask = (lot_retested['artifact_latest_timestamp'].fillna(lot_retested['earliest_test_time']).apply(pd.to_datetime, errors='coerce')) == latest_retest
        latest_retest_sn = lot_retested[latest_retest_mask]['sn6'].iloc[0] if latest_retest_mask.any() else None
        
        retest_count = len(lot_retested)
    else:
        earliest_retest = None
        latest_retest = None
        earliest_retest_sn = None
        latest_retest_sn = None
        retest_count = 0
    
    report.append({
        'lot': lot,
        'initial_unit_count': initial_count,
        'earliest_initial_test_time': earliest_initial,
        'earliest_initial_test_sn': earliest_initial_sn,
        'latest_initial_test_time': latest_initial,
        'latest_initial_test_sn': latest_initial_sn,
        'retest_unit_count': retest_count,
        'earliest_retest_time': earliest_retest,
        'earliest_retest_sn': earliest_retest_sn,
        'latest_retest_time': latest_retest,
        'latest_retest_sn': latest_retest_sn,
    })

result_df = pd.DataFrame(report)
result_df = result_df.sort_values('earliest_initial_test_time').reset_index(drop=True)

# Save to CSV
output_path = r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\lot_detailed_timeline.csv'
result_df.to_csv(output_path, index=False)

print("=" * 150)
print("LOT DETAILED TIMELINE - INITIAL VS RETEST")
print("=" * 150)
print(result_df.to_string(index=False))
print("=" * 150)
print(f"\nSaved to: {output_path}")
