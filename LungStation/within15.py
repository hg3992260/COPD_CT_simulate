"""Analytic control only. Re-quantify masks exported from the newly completed ON run, holding all networks fixed."""
import json,sys,os,time,numpy as np,hashlib,traceback
from pathlib import Path
import qct,automatic
def read(p):return p.read_text(encoding='utf8')
def control(d):
    log=json.loads(read(d/'on/proof.json'))
    result=json.loads(read(d/'on/output.json'))
    assert log['emptyAtStart'] and log['mode']=='on' and log['case']==d.name
    folders=Path('build/offline',log['profile'],'offline-cache/qct')
    files=log['inferences']
    native=next(x['folder'] for x in files if x['name']=='tree')
    grid=next(x['folder'] for x in files if x['folder']!=native)
    for x in files:
        file=folders/x['folder']/(x['name']+'.nii.gz')
        with file.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==x['sha256']
    def exported(img,a,prepared=None,anatomy_only=False):
        if anatomy_only:return automatic.read_mask(folders/grid/'anatomy.nii.gz',img)
        return tuple(automatic.read_mask(folders/native/(k+'.nii.gz'),img) for k in ('anatomy','tree'))
    request=json.loads(read(Path('results/JNDX',d.name,'input.json')))
    request.update(workflow='single',auto=True,mode='mapped',profile='standard',policy='audit')
    def quantify(on):
        r=qct.run(dict(request,refineLobes=on),model_loader=exported)
        return r['data']
    recheck=quantify(True)
    assert recheck==result['data'],[(k,j,w,result['data'][k].get(j)) for k,v in recheck.items() for j,w in v.items() if w!=result['data'][k].get(j)][:8]
    before=quantify(False)
    assert abs(before['whole_lung']['LAA']-result['qc']['insp']['refinement']['nativeLAA'])<1e-8
    (d/'control.json').write_text(json.dumps(before,default=float,allow_nan=False),encoding='utf8')
    print(d.name,'ON replay matched, same-pass baseline verified',flush=True)
if __name__=='__main__':
    assert 'resources' in str(qct.__file__)
    for n in [4,1,2,3,5,6]:
        d=Path('results/cold15/CASE_%02d'%n)
        if (d/'control.json').exists():continue
        while not (d/'on/proof.json').exists():
            if 'END' in Path('logs/cold15.txt').read_text(errors='replace'):break
            time.sleep(8)
        try:control(d)
        except Exception:traceback.print_exc()
