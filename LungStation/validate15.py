from pathlib import Path
import json,SimpleITK as s,numpy as np
import automatic as auto,preprocess as pp,density_protocol as dp
from lobe_refine import refine
out=Path('results/v15')
out.mkdir(exist_ok=True,parents=True)
records=[]
for p in sorted(Path('results/JNDX').glob('CASE_??')):
    task=Path('results/grid_study')/p.name
    params=json.loads((p/'input.json').read_text())
    img,_,_=pp.read_series(params['insp'],params.get('uid'))
    raw=s.GetArrayViewFromImage(img)
    meta=json.loads((task/'grid.json').read_text(encoding='utf8'))
    grid=s.Image(meta['outputSize'],s.sitkUInt8)
    grid.SetSpacing(meta['outputSpacing']);grid.SetOrigin(meta['outputOrigin']);grid.SetDirection(meta['outputDirection'])
    atlas=auto.read_mask(task/'anatomy.nii.gz',grid)
    support=s.Image(img.GetSize(),s.sitkUInt8)+1
    support.CopyInformation(img)
    valid=pp.label_on(support,grid)
    before=dp.transfer(img,grid,atlas,valid,support)
    q={}
    after=refine(raw,before,img,support,q,grid,atlas,valid)
    a=q['refinement']
    actual=json.loads((task/'mapped/result.json').read_text(encoding='utf8'))['data']['whole_lung']['LAA']
    assert abs(actual-a['nativeLAA'])<1e-5,(actual,a)
    assert set(np.unique(after))==set(range(6))
    def faces(arr):
        return sum(int(np.count_nonzero(np.diff(arr,axis=i))) for i in range(3))
    q.update(case=p.name,facesBefore=faces(before),facesAfter=faces(after))
    print(p.name,a['delta_pp'],a['deltaML'],min(a['lobeDice']),q['facesBefore'],q['facesAfter'])
    records.append(q)
    (out/'refinement.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf8')
