"""Exploratory axial sections, not anatomical branch counts."""
import numpy as np
from scipy import ndimage as ndi

def sections(lumen,wall,spacing,start,d):
    dx,dy,_=spacing
    rows=[]
    for z,(inside,shell) in enumerate(zip(lumen,wall)):
        if not inside.any():continue
        labels,n=ndi.label(inside)
        dist,idx=ndi.distance_transform_edt(~inside,sampling=(dy,dx),return_indices=True)
        near=labels[tuple(idx)]
        areas=np.bincount(labels.ravel())*dx*dy
        walls=np.bincount(near[shell & ~inside & (dist<=4)],minlength=n+1)*dx*dy
        for k,box in enumerate(ndi.find_objects(labels),1):
            h,w=[s.stop-s.start for s in box]
            if max(h*dy,w*dx)>1.6*min(h*dy,w*dx) or not walls[k] or areas[k]<4*dx*dy:continue
            la,wa=areas[k],walls[k]
            rows.append(dict(slice=z+start+1,section=k,LA=la,WA=wa,WApc=100*wa/(wa+la),LD=2*np.sqrt(la/np.pi),Pi=2*np.sqrt(np.pi*la)))
    if not rows:raise ValueError('无满足条件的轴向气道截面')
    for k in ['LA','WA','WApc','LD']:d[k]=np.median([r[k] for r in rows])
    fit=[(r['Pi'],np.sqrt(r['WA'])) for r in rows if 6<=r['Pi']<=20]
    if len(fit)>=6:
        x,y=np.array(fit).T
        if x.min()<=10<=x.max() and np.ptp(x)>1 and y.var()>0:
            slope,intercept=np.polyfit(x,y,1)
            d.update(Slope=slope,Intercept=intercept,R2=1-(y-slope*x-intercept).var()/y.var(),Pi10=slope*10+intercept)
    return rows
