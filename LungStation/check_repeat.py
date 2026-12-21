import json, numpy as np,nibabel as nb,hashlib
from pathlib import Path
p=Path('results/grid_study/CASE_06')
meta=json.loads((p/'grid.json').read_text(encoding='utf8'))
def load(path):return np.asarray(nb.load(path).dataobj).T.copy()
for loc in Path('cache/qct').iterdir():
    if not (loc/'anatomy.nii.gz').exists():continue
    if nb.load(loc/'image.nii.gz').shape!=(448,448,416):continue
    if hashlib.sha256(load(loc/'image.nii.gz')).hexdigest()!=meta['sha256']:continue
    a=load(p/'anatomy.nii.gz');b=load(loc/'anatomy.nii.gz')
    m=(a!=b)&(np.isin(a,range(10,15))|np.isin(b,range(10,15)))
    print('same grid HU, different labels',m.sum(),np.unique(np.array([a[m],b[m]]).T,axis=0,return_counts=True))
    break
