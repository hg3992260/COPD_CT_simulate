"""Evaluate the candidate without enabling it in the workstation."""
from grid_measure import base,cohort,save,qct,time,sys,traceback,json
import numpy as np,SimpleITK as s
import automatic as auto, preprocess as pp
from density_protocol import lung_labels,transfer,audit

def run_one(p):
    task=base/p.name
    params=json.loads((p/'input.json').read_text())
    checks={}
    def assembly(img,vol,_):
        anatomy,tree=auto.model(img,vol,p)
        meta=json.loads((task/'grid.json').read_text(encoding='utf8'))
        grid=s.Image(meta['outputSize'],s.sitkUInt8)
        grid.SetSpacing(meta['outputSpacing']);grid.SetOrigin(meta['outputOrigin']);grid.SetDirection(meta['outputDirection'])
        raw_lobes=lung_labels(anatomy)
        atlas=auto.read_mask(task/'anatomy.nii.gz',grid)
        support=s.Image(img.GetSize(),s.sitkUInt8)+1
        support.CopyInformation(img)
        labels=transfer(img,grid,atlas,pp.label_on(support,grid),support)
        checks.update(audit(vol,raw_lobes,labels,img.GetSpacing()))
        # Pass labels separately to preserve original non-pulmonary anatomy.
        return anatomy,tree,labels
    res=qct.run(dict(params,mode='compare',profile='standard',policy='audit'),model_loader=assembly)
    assert len(res['data'])==8
    assert np.isclose(res['data']['whole_lung']['LAA'],checks['mappedLAA'])
    original=json.loads((p/'result.json').read_text(encoding='utf8'))['data']['whole_lung']
    assert np.isclose(original['LAA'],checks['nativeLAA'])
    res['qc']['insp'].update(mode='mapped',labelAudit=checks)
    res.update(batch=True,note=p.name+' · 标准肺叶回映 · 原始 HU 与原始气道血管')
    save(task/'mapped',res)
    print(p.name,checks['mappedLAA'],checks['delta_pp'],checks['lungDice'],flush=True)

if __name__=='__main__':
    for p in sorted(cohort.glob('CASE_??')):
        if len(sys.argv)>1 and p.name not in sys.argv[1:]:continue
        stop=time.time()+850
        while not (base/p.name/'anatomy.nii.gz').is_file() and time.time()<stop:time.sleep(2)
        try:run_one(p)
        except Exception:traceback.print_exc()
