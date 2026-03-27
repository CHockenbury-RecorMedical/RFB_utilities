import pandas as pd

df = pd.read_csv(r'O:\Operations\Christian\localWork\NCMR-1026\unit-test-data\unit_summary.csv')

# Filter to units that have artifacts (the relevant ones)
has_artifacts = df[df['staged_artifact_count'] > 0].copy()

# Check multi-test flags
multi_compiled = has_artifacts[has_artifacts['multi_test_flag'] == True]
multi_artifact = has_artifacts[has_artifacts['artifact_multi_timestamp_flag'] == True]

print("=" * 70)
print("MULTI-TEST DETECTION (Units with Artifacts Only)")
print("=" * 70)
print(f'Total units with artifacts:                {len(has_artifacts):,}')
print()
print(f'Units with multiple tests (compiled data): {len(multi_compiled):,}')
print(f'Units with multiple artifact timestamps:   {len(multi_artifact):,}')
print("=" * 70)

if len(multi_compiled) > 0:
    print("\nUnits tested multiple times (from compiled HRU data):")
    print(multi_compiled[['lot', 'sn6', 'distinct_test_time_count', 'earliest_test_time', 'latest_test_time']].to_string(index=False))

if len(multi_artifact) > 0:
    print("\n" + "=" * 70)
    print("Units with multiple artifact file timestamps:")
    print(multi_artifact[['lot', 'sn6', 'artifact_distinct_timestamp_count', 'artifact_earliest_timestamp', 'artifact_latest_timestamp']].to_string(index=False))
