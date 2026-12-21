"""Bundle only reviewed, coded analytical tables and offline viewer."""
from pathlib import Path
import zipfile, json, re, csv
root=Path(__file__).resolve().parent
out=root/'results/phase_testing'
target=out.parent/'LungStation-phase-validation.zip'
files=['review.html','boundaries.json']+[k+'.csv' for k in ['single_runs','regions','branches','all_fields','grid','series','checks','pair_screen','local_roi','same_roi']]
ids=set()
for f in (root/'build/phase_testing').glob('*-index.json'):
    for r in json.loads(f.read_text(encoding='utf8'))['series']:
        for k in ('study','uid','frame','patient'):
            if len(r[k])>=7:ids.add(r[k])
for name in files:
    txt=(out/name).read_text(encoding='utf-8-sig')
    assert not any(s in txt for s in ids),name
    assert not re.search(r'[a-zA-Z]:\\|\b\d+(?:\.\d+){5,}\b',txt),name
    if name.endswith('csv'):
        with (out/name).open(encoding='utf-8-sig') as f:
            for row in csv.reader(f):
                assert not any(x.startswith(('=','+','@')) for x in row)
with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as z:
    for name in files:z.write(out/name,name)
with zipfile.ZipFile(target) as z:
    assert z.testzip() is None and z.namelist()==files
print(target,len(files),target.stat().st_size)
