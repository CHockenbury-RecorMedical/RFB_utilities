import pandas as pd
import numpy as np

# Load unit summary
df = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\unit_summary.csv')

# Filter out retested units AND units without compiled HRU data
df_single_test = df[
    (df['multi_test_flag'] != True) & 
    (df['artifact_multi_timestamp_flag'] != True) &
    (df['has_hru_in_compiled_dataset'] == True) &
    (df['earliest_test_time'].notna())
].copy()

# Convert to datetime
df_single_test['earliest_test_time'] = pd.to_datetime(df_single_test['earliest_test_time'])

print(f"Total units with artifacts: {len(df)}")
print(f"Units excluded (retested or no compiled HRU data): {len(df) - len(df_single_test)}")
print(f"Units included (single test with valid data): {len(df_single_test)}")
print()

# Group by lot and get earliest/latest test times
lot_stats = df_single_test.groupby('lot').agg(
    earliest_test_time=('earliest_test_time', 'min'),
    latest_test_time=('earliest_test_time', 'max'),
    unit_count=('sn6', 'count')
).reset_index()

# For each lot, find which SN had earliest and latest tests
lot_stats_full = []
for lot in lot_stats['lot'].values:
    lot_data = df_single_test[df_single_test['lot'] == lot]
    
    earliest_time = lot_data['earliest_test_time'].min()
    latest_time = lot_data['earliest_test_time'].max()
    
    # Get SN with earliest test
    earliest_sn = lot_data[lot_data['earliest_test_time'] == earliest_time]['sn6'].iloc[0]
    
    # Get SN with latest test
    latest_sn = lot_data[lot_data['earliest_test_time'] == latest_time]['sn6'].iloc[0]
    
    lot_stats_full.append({
        'lot': lot,
        'unit_count': len(lot_data),
        'earliest_test_time': earliest_time,
        'earliest_test_sn': earliest_sn,
        'latest_test_time': latest_time,
        'latest_test_sn': latest_sn
    })

result_df = pd.DataFrame(lot_stats_full)
result_df = result_df.sort_values('earliest_test_time').reset_index(drop=True)

# Save to CSV
output_path = r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\lot_test_timeline.csv'
result_df.to_csv(output_path, index=False)

print("=" * 100)
print("LOT TEST TIMELINE (Excluding Retested Units)")
print("=" * 100)
print(result_df.to_string(index=False))
print("=" * 100)
print(f"\nSaved to: {output_path}")
print(f"Total lots: {len(result_df)}")
