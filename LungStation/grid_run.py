"""Regenerate 1 mm segmentations with a new work directory, independent of GUI caches."""
from pathlib import Path
import time,json,sys,subprocess,hashlib
import nibabel as nb,numpy as np
import SimpleITK as s
from cohort import cohort
import automatic,preprocess as pp
base=cohort.parent/'grid_study'
def create(p):
    task=base/p.name
    task.mkdir(exist_ok=True,parents=True)
    if (task/'grid.json').is_file():return
    params=json.loads((p/'input.json').read_text())
    im,ds,q=pp.read_series(params['insp'],params['uid'])
    grid,valid=pp.normalize(im,q,'standard')
    a=s.GetArrayViewFromImage(grid)
    assert a.shape==(416,448,448)
    nb.save(nb.Nifti1Image(a.T,automatic.affine(grid)),task/'image.nii.gz')
    q['sha256']=hashlib.sha256(a).hexdigest()
    (task/'grid.json').write_text(json.dumps(q,ensure_ascii=False,indent=2),encoding='utf8')
    print(p.name,'ready',flush=True)
if __name__=='__main__':
        base.mkdir(exist_ok=True)
        cfg=json.loads((pp.BASE/'models.json').read_text())
        proc=subprocess.Popen([cfg['python'],'-X','utf8','-u','grid_gpu.py'])
        try:
            for p in sorted(cohort.glob('CASE_??')):create(p)
        except BaseException:
            proc.terminate()
            raise
        if proc.wait():raise RuntimeError('model process failed')
