from pathlib import Path
from rfb_plotter_poly import scan_and_load_data, align_runs_to_pulse_start

input_dir = Path(r'O:\Operations\Christian\NCMR-1044\M5118\staging')
df = scan_and_load_data(input_dir)

print('\nBEFORE ALIGNMENT:')
for run in ['debug_run1', 'debug_run5', 'debug_run6']:
    unit_cycle_data = df[(df['unit_id'] == '043108') & (df['cycle'] == 1) & (df['run_label'] == run)]
    print(f'{run}:')
    print(f'  time range: {unit_cycle_data["time_s"].min():.2f}s to {unit_cycle_data["time_s"].max():.2f}s')
    print(f'  num samples: {len(unit_cycle_data)}')

# Apply alignment
df_aligned = align_runs_to_pulse_start(df, min_power_w=1.0)

print('\nAFTER ALIGNMENT:')
for run in ['debug_run1', 'debug_run5', 'debug_run6']:
    unit_cycle_data = df_aligned[(df_aligned['unit_id'] == '043108') & (df_aligned['cycle'] == 1) & (df_aligned['run_label'] == run)]
    print(f'{run}:')
    print(f'  time range: {unit_cycle_data["time_s"].min():.2f}s to {unit_cycle_data["time_s"].max():.2f}s')
    print(f'  num samples: {len(unit_cycle_data)}')
    
    # Find pulse start
    power_mask = unit_cycle_data['Power1_W'] > 1.0
    if power_mask.any():
        pulse_idx = power_mask.idxmax()
        pulse_time = unit_cycle_data.loc[pulse_idx, 'time_s']
        print(f'  pulse start (power > 1W): {pulse_time:.4f}s')
