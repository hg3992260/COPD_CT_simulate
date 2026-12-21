"""List native imports outside the desktop distribution and Windows system directories."""
from pathlib import Path
import os,collections,json
import pefile
base=Path('..','dist','LungStation-Offline-x64')
include={'.pyd','.dll','.exe'}
bins=[p for p in base.rglob('*') if p.is_file() and p.suffix.lower() in include]
known={p.name.lower() for p in bins}
windows={p.name.lower() for p in Path(os.environ['SystemRoot'],'System32').glob('*.dll')}
extra=collections.defaultdict(list)
system=set()
for p in bins:
    with pefile.PE(str(p),fast_load=True) as pe:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
        for d in getattr(pe,'DIRECTORY_ENTRY_IMPORT',[]):
            k=d.dll.decode().lower()
            if k in known or k.startswith(('api-ms-','ext-ms-')):continue
            if k in windows:system.add(k)
            else:extra[k].append(p.name)
print('native binaries',len(bins),'system DLLs',len(system),'other',dict(extra))
Path('logs/native-imports.json').write_text(json.dumps(dict(files=len(bins),system=sorted(system),other=extra),indent=2))
