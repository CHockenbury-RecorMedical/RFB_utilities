import re, os
from pathlib import Path
from collections import defaultdict
BASE=Path(r'O:\Operations\Christian\NCMR-1044\M5118')
OCTIV=re.compile(r"^(?P<unit>.+?)[_-](?P<cycle>\d+).*octiv.*\.csv$",re.IGNORECASE)
GENERIC=re.compile(r"^(?P<unit>[^_-]+)(?:[-_](?P<cycle>\d+))?",re.IGNORECASE)

def infer(fp):
    try:
        rel=fp.relative_to(BASE)
        parts=rel.parts
        if len(parts)>1:
            folder=parts[0].lower()
            if 'original' in folder:
                return 'original'
            if 'debug' in folder:
                return 'debug'
    except Exception:
        pass
    return 'unknown'

groups=defaultdict(list)
for root,dirs,files in os.walk(BASE):
    for fn in files:
        ext=Path(fn).suffix.lower()
        if ext not in {'.csv','.mat','.log','.rfb'}:
            continue
        fp=Path(root)/fn
        if 'staging' in str(fp).lower():
            continue
        name_only=fp.stem
        m=OCTIV.match(fn)
        if m:
            unit=m.group('unit'); cycle=int(m.group('cycle'))
        else:
            mg=GENERIC.match(name_only)
            if not mg:
                continue
            unit=mg.group('unit')
            cycle=int(mg.group('cycle')) if mg.group('cycle') else None
        groups[(unit,infer(fp))].append(fp)

for (u,s),files in groups.items():
    if '.' in u:
        print('BAD UNIT',u,'source',s,'examples',files[:3])
