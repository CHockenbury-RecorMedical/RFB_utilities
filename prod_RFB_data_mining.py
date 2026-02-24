import os
import pandas as pd
from datetime import datetime
from pathlib import Path
import re
import hashlib
import plotly.graph_objects as go
import win32api
import win32security

def scan_csv_files(directory, test_mode=False, max_files=None):
    """
    Scans directory and subdirectories for CSV files and collects metadata.

    Args:
        directory (str): Path to the directory to scan
        test_mode (bool): If True, print debug information
        max_files (int): Maximum number of files to process (for testing)

    Returns:
        pd.DataFrame: DataFrame with file information
    """
    file_data = []
    file_count = 0

    # Walk through directory and subdirectories
    for root, dirs, files in os.walk(directory):
        rel_path = os.path.relpath(root, directory)
        if rel_path == '.':
            continue  # Skip files in the root directory
        first_folder = rel_path.split(os.sep)[0]
        if not re.match(r'M\d{4}$', first_folder):
            continue  # Only process folders matching Mxxxx format

        for file in files:
            if file.lower().endswith('.csv') and len(file.lower()) == 10:
                file_path = os.path.join(root, file)

                if test_mode:
                    print(f"Processing file {file_count + 1}: {file_path}")

                try:
                    # Get file statistics
                    stat_info = os.stat(file_path)

                    # Get creation and modification times
                    created_time = datetime.fromtimestamp(stat_info.st_ctime)
                    modified_time = datetime.fromtimestamp(stat_info.st_mtime)

                    # Calculate time difference
                    time_diff_seconds = (modified_time - created_time).total_seconds()

                    # Get file size
                    file_size = stat_info.st_size

                    # Count lines in file
                    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                        line_count = sum(1 for _ in f)

                    # Get file owner
                    try:
                        if test_mode:
                            print(f"  Attempting to get owner for: {file_path}")
                        sd = win32security.GetFileSecurity(file_path, win32security.OWNER_SECURITY_INFORMATION)
                        owner_sid = sd.GetSecurityDescriptorOwner()
                        sid_string = win32security.ConvertSidToStringSid(owner_sid)
                        if test_mode:
                            print(f"  SID: {sid_string}")
                        # Known SID mapping
                        if sid_string == 'S-1-5-21-1465618534-1309800105-556616452-2214':
                            file_owner = 'RECORMEDICAL\\ProductionRFB'
                        else:
                            # Try to resolve
                            try:
                                owner_name, domain, type = win32security.LookupAccountSid(None, owner_sid)
                                file_owner = f"{domain}\\{owner_name}"
                            except Exception as e:
                                file_owner = 'Unknown'
                                if test_mode:
                                    print(f"  Lookup failed: {e}")
                        if test_mode:
                            print(f"  Owner found: {file_owner}")
                    except Exception as e:
                        file_owner = 'Unknown'
                        if test_mode:
                            print(f"  Owner lookup failed: {e}")

                    # Determine modification type based on time difference magnitude
                    if abs(time_diff_seconds) <= 5:
                        mod_type = 'Normal (0-5s)'
                    elif time_diff_seconds > 0:
                        # Positive time differences (modified after creation)
                        if time_diff_seconds <= 175:
                            mod_type = 'Benign (5-175s)'
                        elif time_diff_seconds <= 750:
                            mod_type = 'Probable Benign (175-750s)'
                        elif time_diff_seconds <= 4000:
                            mod_type = 'Potential Issue (750-4000s)'
                        else:
                            mod_type = 'Likely Modification (4000s+)'
                    else:
                        # Negative time differences (created after modified - copied files)
                        # Special case for O: drive issue period
                        if datetime(2025, 8, 5).date() <= created_time.date() <= datetime(2025, 9, 12).date():
                            mod_type = 'Copied (O: drive issue 8/5-9/12/2025)'
                        elif abs(time_diff_seconds) <= 200:
                            mod_type = 'Copied - Network Delay (small)'
                        elif abs(time_diff_seconds) <= 4000:
                            mod_type = 'Copied - Potential Issue (medium)'
                        else:
                            mod_type = 'Copied - Likely Moved (large)'

                    # Check if owner is not ProductionRFB
                    if file_owner != 'RECORMEDICAL\\ProductionRFB' and file_owner != 'Unknown':
                        if mod_type == 'Modified':
                            mod_type = 'Altered + Modified'
                        elif mod_type.startswith('Copied'):
                            mod_type = 'Altered + Copied'
                        else:
                            mod_type = 'Altered'

                    # Format dates as strings for Excel
                    created_str = created_time.strftime('%m/%d/%y %H:%M')
                    modified_str = modified_time.strftime('%m/%d/%y %H:%M')

                    # Determine flag (1 if significantly different timestamps, 0 otherwise)
                    significant_threshold = 1  # seconds
                    flag = 1 if abs(time_diff_seconds) > significant_threshold else 0

                    # Compute MD5 hash only for flagged files to speed up processing
                    if flag == 1:
                        hash_md5 = hashlib.md5()
                        with open(file_path, 'rb') as f:
                            for chunk in iter(lambda: f.read(4096), b""):
                                hash_md5.update(chunk)
                        file_hash = hash_md5.hexdigest()
                    else:
                        file_hash = 'Not computed (insignificant time difference)'

                    file_data.append({
                        'File Name': file,
                        'Lot': first_folder,
                        'File Creation Date': created_str,
                        'File Modified Date': modified_str,
                        'Time Difference (seconds)': time_diff_seconds,
                        'File Size (bytes)': file_size,
                        'Line Count': line_count,
                        'Owner': file_owner,
                        'Modification Type': mod_type,
                        'MD5 Hash': file_hash,
                        'Full File Path': file_path,
                        'Flag': flag
                    })

                    file_count += 1
                    if max_files and file_count >= max_files:
                        if test_mode:
                            print(f"Reached max files limit: {max_files}")
                        return pd.DataFrame(file_data)

                except Exception as e:
                    print(f"Error processing {file_path}: {e}")

    return pd.DataFrame(file_data)

def main(test_mode=False, max_files=None):
    # Specify the directory to search
    directory = r'O:\Transducers\Transducer Efficiency Testing\FXT-0161 RFB-2000 Transducer Efficiency Measurement System'
    output_folder = r'O:\Operations\Christian\RFB_utilities'

    # Validate directory exists
    if not os.path.isdir(directory):
        print(f"Error: Directory '{directory}' does not exist.")
        return

    print(f"\nScanning directory: {directory}")
    if test_mode:
        print(f"TEST MODE: Processing maximum {max_files} files with debug output")
    print("Looking for CSV files in all subdirectories...\n")

    # Scan for CSV files
    df = scan_csv_files(directory, test_mode=test_mode, max_files=max_files)

    if df.empty:
        print("No CSV files found in the specified directory.")
        return

    # Generate unique filename with timestamp
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_file = os.path.join(output_folder, f'csv_file_report_{timestamp}.xlsx')
    df.to_excel(output_file, index=False, sheet_name='CSV Files')

    # Calculate statistics
    total_count = len(df)
    significant_count = (df['Flag'] == 1).sum()

    # Count by modification type categories
    normal_count = len(df[df['Modification Type'] == 'Normal (0-5s)'])
    benign_count = len(df[df['Modification Type'] == 'Benign (5-175s)'])
    probable_benign_count = len(df[df['Modification Type'] == 'Probable Benign (175-750s)'])
    potential_issue_count = len(df[df['Modification Type'] == 'Potential Issue (750-4000s)'])
    likely_modification_count = len(df[df['Modification Type'] == 'Likely Modification (4000s+)'])
    copied_small_count = len(df[df['Modification Type'] == 'Copied - Network Delay (small)'])
    copied_medium_count = len(df[df['Modification Type'] == 'Copied - Potential Issue (medium)'])
    copied_large_count = len(df[df['Modification Type'] == 'Copied - Likely Moved (large)'])
    o_drive_issue_count = len(df[df['Modification Type'].str.contains('O: drive issue')])
    altered_count = len(df[df['Modification Type'].str.contains('Altered')])

    # Print results
    print(f"Total CSV files found: {total_count}")
    print(f"Files with significant timestamp differences (>1 second): {significant_count}")
    print(f"\nModification Type Breakdown:")
    print(f"  Normal (0-5s): {normal_count}")
    print(f"  Benign (5-175s): {benign_count}")
    print(f"  Probable Benign (175-750s): {probable_benign_count}")
    print(f"  Potential Issue (750-4000s): {potential_issue_count}")
    print(f"  Likely Modification (4000s+): {likely_modification_count}")
    print(f"  Copied - Network Delay (small): {copied_small_count}")
    print(f"  Copied - Potential Issue (medium): {copied_medium_count}")
    print(f"  Copied - Likely Moved (large): {copied_large_count}")
    print(f"  Files affected by O: drive issue (8/5-9/12/2025): {o_drive_issue_count}")
    print(f"Files with non-ProductionRFB owner: {altered_count}")
    print(f"\nReport saved to: {output_file}")

    # Get unique owner names excluding generic ones
    actual_owners = df[~df['Owner'].isin(['Unknown', 'Network User'])]['Owner'].unique()
    print(f"\nSpecific account owners (excluding 'Unknown' and 'Network User'):")
    for owner in sorted(actual_owners):
        count = len(df[df['Owner'] == owner])
        print(f"  {owner}: {count} files")

    if test_mode:
        print("\nSample of processed files:")
        print(df[['File Name', 'Owner', 'Modification Type']].head())

    # Create histogram of time differences
    fig = go.Figure(data=[go.Histogram(
        x=df['Time Difference (seconds)'],
        nbinsx=100,
        marker_color='blue',
        opacity=0.7
    )])

    fig.update_layout(
        title='Distribution of Time Differences Between File Creation and Modification',
        xaxis_title='Time Difference (seconds)<br><i>Negative = Created after Modified (copied files)</i>',
        yaxis_title='Number of Files',
        bargap=0.1
    )

    # Add vertical lines at the categorization thresholds
    fig.add_vline(x=5, line_dash="dot", line_color="green", annotation_text="Normal/Benign")
    fig.add_vline(x=175, line_dash="dot", line_color="orange", annotation_text="Benign/Probable")
    fig.add_vline(x=750, line_dash="dot", line_color="red", annotation_text="Probable/Issue")
    fig.add_vline(x=4000, line_dash="dot", line_color="purple", annotation_text="Issue/Likely")
    fig.add_vline(x=-200, line_dash="dot", line_color="blue", annotation_text="Copied thresholds")
    fig.add_vline(x=-4000, line_dash="dot", line_color="blue")

    fig.show()

if __name__ == "__main__":
    # Full processing mode (change to test_mode=True, max_files=5 for testing)
    main(test_mode=False, max_files=None)