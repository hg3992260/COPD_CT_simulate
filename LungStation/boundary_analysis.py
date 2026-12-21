"""Voxel accounting on the analysis grid. Both masks refer to the same CT."""
import numpy as np

def compare_labels(img,ct,original,display,selection,instances=None):
    rows=[]
    for z in range(selection.start,selection.stop):
        x=original[z];y=display[z]
        a=x>0;b=y>0;l=ct[z]<-950
        add=b&~a;drop=a&~b
        counts=[int(np.count_nonzero(m)) for m in
                (a,a&l,b,b&l,add,add&l,drop,drop&l,a&b&(x!=y))]
        rows.append(dict(index=z+1,instance=instances[z] if instances else None,
                         z=img.TransformIndexToPhysicalPoint((0,0,z))[2],counts=counts))
    totals=[int(t) for t in np.sum([r['counts'] for r in rows],axis=0)]
    n,l,m,r,g,u,s,w,_=totals
    if min(n,m)==0:raise ValueError('所选层段缺少可比较的肺区')
    if n+g-s!=m or l+u-w!=r:raise ValueError('肺区边界变化计数不一致')
    for row in rows:
        a,b,c,d=row['counts'][:4]
        row['pp']=100*((d-b)-(l/n)*(c-a))/m
    v=float(np.prod(img.GetSpacing())/1000)
    return dict(counts=totals,slices=rows,deltaML=(m-n)*v,deltaLowML=(r-l)*v,
                deltaPP=100*(r/m-l/n),lowPP=100*(r-l)/m,volumePP=-100*(l/n)*(m-n)/m)
