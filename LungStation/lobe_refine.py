"""Boundary-only 2x supersampling of one-hot masks in physical CT coordinates."""
import itertools
import numpy as np
from scipy import ndimage as ndi
import SimpleITK as sitk
from density_protocol import audit, lung_labels

def basis(img):
    return (np.asarray(img.GetDirection()).reshape(3,3) @ np.diag(img.GetSpacing()))[:,::-1]

def refine(raw, labels, target, valid, report, grid=None, atlas=None, grid_valid=None, status=lambda _:None):
    if grid is None:
        grid, source=target,labels
    else:
        source=lung_labels(atlas)
        source[sitk.GetArrayViewFromImage(grid_valid)==0]=0
    good=sitk.GetArrayViewFromImage(valid)>0
    labels[~good]=0
    edge=(ndi.maximum_filter(labels,3)!=ndi.minimum_filter(labels,3)) & good
    xyz=np.array(np.nonzero(edge))
    del edge,good
    if not xyz.size:return labels
    inverse=np.linalg.inv(basis(grid))
    transform=inverse @ basis(target)
    origin=inverse @ (np.array(target.GetOrigin())-grid.GetOrigin())
    center=(transform @ xyz + origin[:,None]).astype('f')
    offsets=np.array(list(itertools.product([-.25,.25],repeat=3))) @ transform.T
    sp=np.array(grid.GetSpacing()[::-1])
    sigma=np.minimum(.55/sp,.85)
    margin=np.ceil(4*sigma+np.abs(offsets).max(axis=0)+1).astype(int)
    total=np.zeros(xyz.shape[1],'f')
    best=np.zeros_like(total)
    winner=np.zeros(total.shape,'u1')
    for k,roi in enumerate(ndi.find_objects(source,max_label=5),1):
        if not roi:continue
        status(f'肺叶边界 2× 上采样 · 第 {k} / 5 叶')
        lo=np.maximum(0,[s.start for s in roi]-margin)
        hi=np.minimum(source.shape,[s.stop for s in roi]+margin)
        crop=tuple(map(slice,lo,hi))
        channel=ndi.gaussian_filter((source[crop]==k).astype('f'),sigma,mode='nearest')
        ids=np.flatnonzero(((center>=lo[:,None]-1)&(center<=hi[:,None])).all(axis=0))
        for start in range(0,ids.size,150000):
            idx=ids[start:start+150000]
            pos=center[:,idx]-lo[:,None]
            prob=np.zeros(len(idx),'f')
            for offset in offsets:
                prob+=ndi.map_coordinates(channel,pos+offset[:,None],order=1,mode='nearest')
            total[idx]+=prob
            better=prob>best[idx]
            best[idx[better]]=prob[better]
            winner[idx[better]]=k
    result=labels.copy()
    result[tuple(xyz)]=np.where(total>=4,winner,0)
    before=np.bincount(labels.ravel(),minlength=6)
    after=np.bincount(result.ravel(),minlength=6)
    if np.any((before>0)!=(after>0)):
        report.setdefault('warnings',[]).append('上采样改变了肺叶类别，已保留原分割')
        return labels
    stats=audit(raw,labels,result,target.GetSpacing())
    stats.update(changed=int(np.count_nonzero(result!=labels)),samples=8,
                 deltaML=stats['gainedML']-stats['lostML'],sigmaMM=(sigma*sp).tolist()[::-1])
    report['refinement']=stats
    if abs(stats['delta_pp'])>.1 or min([d for i,d in enumerate(stats['lobeDice'],1) if before[i]])<.98:
        report.setdefault('warnings',[]).append('边界调整后 LAA 变化超过 0.1 个百分点或肺叶 Dice 低于 0.98，建议复核叠加图')
    return result
