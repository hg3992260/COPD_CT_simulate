"""Map only labels. Preserve source intensities and native airway/vessel sampling."""
import numpy as np
import SimpleITK as sitk
import preprocess as pp

def lung_labels(atlas):
    return np.where((atlas>=10)&(atlas<=14),atlas-9,0).astype('u1')

def transfer(native,grid,grid_atlas,valid_grid,valid_native):
    mask=lung_labels(grid_atlas)
    mask[sitk.GetArrayViewFromImage(valid_grid)==0]=0
    source=sitk.GetImageFromArray(mask)
    source.CopyInformation(grid)
    target=sitk.GetArrayFromImage(pp.label_on(source,native))
    target[sitk.GetArrayViewFromImage(valid_native)==0]=0
    if not np.any(target):raise ValueError('肺叶回映后无有效体素')
    return target

def audit(raw,original,optimized,spacing):
    old=original>0;new=optimized>0
    common=(old&new).sum()
    if not old.any() or not new.any():raise ValueError('空肺区，无法对照')
    v=float(np.prod(spacing)/1000)
    low=raw<-950
    a=100*(old&low).sum()/old.sum()
    b=100*(new&low).sum()/new.sum()
    return dict(nativeLAA=a,mappedLAA=b,delta_pp=b-a,lungDice=2*common/(old.sum()+new.sum()),
                gainedML=((~old)&new).sum()*v,lostML=(old&(~new)).sum()*v,
                gainedLowML=((~old)&new&low).sum()*v,lostLowML=(old&(~new)&low).sum()*v,
                lobeDice=[2*((original==i)&(optimized==i)).sum()/max(1,(original==i).sum()+(optimized==i).sum()) for i in range(1,6)])
