import os
import subprocess

# Directory to check (same as in the main script)
directory = r'O:\Transducers\Transducer Efficiency Testing\FXT-0161 RFB-2000 Transducer Efficiency Measurement System'

print("Debugging file owner lookup using PowerShell SID translation...")
print("This will attempt to get owners for the first few CSV files found.\n")

file_count = 0
max_files = 200  # Limit to 5 files for debugging

for root, dirs, files in os.walk(directory):
    rel_path = os.path.relpath(root, directory)
    if rel_path == '.':
        continue  # Skip root
    first_folder = rel_path.split(os.sep)[0]
    if not first_folder.startswith('M4730') or len(first_folder) != 5:  # Simplified check
        continue

    for file in files:
        if file.lower().endswith('.csv') and len(file.lower()) == 10:
            file_path = os.path.join(root, file)
            print(f"Checking owner for: {file_path}")
            try:
                # Get the owner SID using Get-Acl
                ps_command = f'$acl = Get-Acl "{file_path}"; $sid = $acl.Owner; if ($sid -like "S-1-*") {{ $ntaccount = New-Object System.Security.Principal.SecurityIdentifier($sid); $ntaccount.Translate([System.Security.Principal.NTAccount]).Value }} else {{ $sid }}'
                result = subprocess.run(['powershell', '-Command', ps_command], capture_output=True, text=True, timeout=10)
                if result.returncode == 0:
                    owner = result.stdout.strip()
                    print(f"  Owner: {owner}")
                else:
                    print(f"  PowerShell failed: {result.stderr}")
            except Exception as e:
                print(f"  Error: {e}")
            print()
            file_count += 1
            if file_count >= max_files:
                break
    if file_count >= max_files:
        break

print("Debug complete.")