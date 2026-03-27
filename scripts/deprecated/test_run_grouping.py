import re, os
from pathlib import Path
from collections import defaultdict
BASE=Path(r'O:\Operations\Christian\NCMR-1044\M5118\debugTesting\DEBUG24FEB\New folder (3)')
OCTIV=re.compile(r"^(?P<unit>.+?)[_-](?P<cycle>\d+).*octiv.*\.csv$",re.IGNORECASE)
GENERIC=re.compile(r"^(?P<unit>[^_-]+)(?:[-_](?P<cycle>\d+))?",re.IGNORECASE)

def infer(fp):
    return 'debug'

entries=[]
for fn in sorted(os.listdir(BASE)):
    fp=BASE/fn
    if not fp.is_file(): continue
    ext=fp.suffix.lower()
    if ext not in ['.csv','.mat','.log','.rfb']: continue
    name_only=fp.stem
    m=OCTIV.match(fn)
    if m:
        unit=m.group('unit'); cycle=int(m.group('cycle'))
    else:
        mg=GENERIC.match(name_only)
        if not mg: continue
        unit=mg.group('unit');
        cycle=int(mg.group('cycle')) if mg.group('cycle') else None
    mtime=os.path.getmtime(fp)
    entries.append((fp,mtime,cycle,fp.parent))

entries.sort(key=lambda x:(x[1],str(x[3])))
print('sorted entries:')
for e in entries:
    print(e[0].name, e[2])

# apply folder-based run assignment mimicking the updated consolidate logic
print('\nassign runs by folder:')
# group entries by their parent directory
folder_map = defaultdict(list)
for entry in entries:
    folder_map[entry[3]].append(entry)

# sort folders by earliest modification time of their contents
sorted_folders = sorted(
    folder_map.items(),
    key=lambda kv: min(e[1] for e in kv[1])
)
for run_number, (folder, flist) in enumerate(sorted_folders, start=1):
    print(f"run {run_number} folder {folder}")
    for fp,mt,cycle,_ in sorted(flist, key=lambda x:(x[1], x[2] if x[2] is not None else -1)):
        print(run_number, fp.name, cycle)
