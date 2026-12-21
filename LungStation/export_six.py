"""Create a local numeric archive without DICOM, preview images or original folders."""
from pathlib import Path
import json,math
root=Path('results')
out=root/'v15'/'six_cases'
def save(rel,data):
    p=out/rel
    p.parent.mkdir(exist_ok=True,parents=True)
    p.write_text(json.dumps(data,allow_nan=False,ensure_ascii=False),encoding='utf8')
def quality(src):
    include=('version','scanner','kernel','algorithm','thickness','inputSize','inputSpacing','maxStepDeviation',
             'slope','intercept','warnings','huRange','profile','outputSize','outputSpacing','kernelPolicy',
             'mode','validFraction','analysisSlices','comparison','labelAudit','native','standard','corrected','bandGains')
    return {k:src[k] for k in include if k in src}
def read(rel):
    return json.loads((root/rel).read_text(encoding='utf8'))
for n in range(1,7):
    case='CASE_%02d'%n
    pre=Path('preflight',case+'.json')
    save(pre,quality(read(pre)))
    for mode,folder in [('原始',Path('JNDX',case)),('1 mm 全程',Path('grid_study',case)),('肺叶回映',Path('grid_study',case,'mapped'))]:
        rel=folder/'result.json'
        r=read(rel)
        data=r['data']
        assert len(data)==8
        for area,d in data.items():
            assert all(v is None or math.isfinite(v) for v in d.values())
        branches=[{k:v for k,v in b.items() if isinstance(v,(int,float))} for b in r['branches']]
        obj={'archive':True,'note':case+' · '+mode+' · 历史存档，未做边界上采样','data':data,'branches':branches}
        if 'qc' in r:obj['qc']={'insp':quality(r['qc']['insp'])}
        save(rel,obj)
print('Saved',len(list(out.rglob('result.json'))),'results')
