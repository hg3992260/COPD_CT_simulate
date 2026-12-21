"""Research geometry in z,y,x mm. Branch IDs describe skeleton paths, not anatomical names."""
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree
from skimage.morphology import skeletonize
from skimage.measure import marching_cubes,mesh_surface_area,perimeter

def dimension(points):
    scales=np.array([2,4,8,16,32],float)
    counts=[len(np.unique(np.floor((points-points.min(0))/s).astype('i4'),axis=0)) for s in scales]
    return -np.polyfit(np.log(scales),np.log(counts),1)[0]

def paths(points,spacing):
    # Suppress diagonal shortcuts where an axis-adjacent connection already exists.
    pairs=cKDTree(points).query_pairs(1.74,output_type='ndarray')
    edges=[set() for _ in points]
    dist=np.sum((points[pairs[:,0]]-points[pairs[:,1]])**2,axis=1)
    for i,j in pairs[np.argsort(dist,kind='stable')]:
        if not edges[i].intersection(edges[j]):
            edges[i].add(j);edges[j].add(i)
    seen=set()
    for i,links in enumerate(edges):
        if len(links)==2:continue
        for j in links:
            if (i,j) in seen:continue
            path=[i,j]
            while len(edges[path[-1]])==2:
                path.append(next(t for t in edges[path[-1]] if t!=path[-2]))
            seen.add((path[-1],path[-2]))
            if len(path)<4:continue
            xyz=points[path]*spacing
            length=np.linalg.norm(np.diff(xyz,axis=0),axis=1).sum()
            chord=np.linalg.norm(xyz[-1]-xyz[0])
            if length>=3 and chord>1:yield path,float(length),max(1.,length/chord)

def plane(lum,wall,p,t,sp,arteries):
    t=t/np.linalg.norm(t)
    u=np.cross(t,np.eye(3)[np.argmin(abs(t))]);u/=np.linalg.norm(u)
    v=np.cross(t,u)
    step=.25
    grid=np.arange(-60,61)*step
    pts=p[:,None,None]+(grid[None,:,None]*u[:,None,None]+grid[None,None,:]*v[:,None,None])/sp[:,None,None]
    inside=ndi.map_coordinates(lum,pts,order=0)
    lab,_=ndi.label(inside)
    k=lab[60,60]
    if not k:return
    y,x=np.nonzero(lab==k)
    if min(y.min(),x.min())<4 or max(y.max(),x.max())>116:return
    if len(x)<12 or max(np.ptp(x),np.ptp(y))>2*min(np.ptp(x),np.ptp(y)):return
    wa=ndi.map_coordinates(wall,pts,order=0)
    # Limit assignment to the near wall of the central lumen.
    shell=wa & ndi.binary_dilation(lab==k,iterations=12)
    la=len(x)*step**2
    w=shell.sum()*step**2
    if w<.5:return
    # Nearby round arterial intersections are candidates, not verified anatomical pairs.
    av=ndi.map_coordinates(arteries,pts,order=0)
    al,_=ndi.label(av)
    candidates=[]
    for i,(ys,xs) in enumerate(ndi.find_objects(al),1):
        if min(ys.start,xs.start)<1 or max(ys.stop,xs.stop)>=121:continue
        yy,xx=np.nonzero(al[ys,xs]==i)
        if len(xx)<16:continue
        dist=step*np.hypot(yy.mean()+ys.start-60,xx.mean()+xs.start-60)
        axes=np.linalg.eigvalsh(np.cov([yy,xx]))
        if axes[0]<=0 or axes[1]>2.25*axes[0] or dist>10:continue
        candidates.append((dist,2*step*np.sqrt(len(xx)/np.pi)))
    return la,w,2*np.sqrt(la/np.pi),100*w/(la+w),min(candidates)[1] if candidates else None,step*perimeter(lab==k,neighborhood=4)

def airway(tree,sp,d,zoffset):
    lumen=tree==1
    lab,n=ndi.label(lumen,np.ones((3,3,3)))
    if not n:return []
    main=lab==(np.argmax(np.bincount(lab.ravel())[1:])+1)
    del lab
    box=ndi.find_objects(main,1)[0]
    box=tuple(slice(max(0,b.start-6),b.stop+6) for b in box)
    off=np.array([b.start for b in box])
    lum=main[box].copy();wall=tree[box]==2
    points=np.argwhere(skeletonize(lum))
    d['MainLumenML']=lum.sum()*np.prod(sp)/1000
    if len(points)<6:return []
    d['AirwayFD']=dimension(points*sp)
    vertices,faces,*_=marching_cubes(np.pad(lum,1),.5,spacing=sp)
    d['AirwaySurface']=mesh_surface_area(vertices,faces)/(lum.sum()*np.prod(sp))
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    pairs=cKDTree(points).query_pairs(1.74,output_type='ndarray')
    weights=np.linalg.norm((points[pairs[:,0]]-points[pairs[:,1]])*sp,axis=1)
    graph=coo_matrix((weights,pairs.T),shape=(len(points),len(points))).tocsr()
    dist=dijkstra(graph,directed=False,indices=int(np.argmax(points[:,0])))
    arteries=tree[box]==3
    rows=[]
    branches=list(paths(points,sp))
    d['TAC']=len(branches)
    if branches:d['Tortuosity']=np.median([t for _,_,t in branches])
    for bid,(path,length,tort) in enumerate(branches,1):
        reverse=dist[path[0]]>dist[path[-1]]
        xy=points[path]
        samples=[]
        for j in sorted(set(round((len(path)-1)*f) for f in (.3,.5,.7))):
            s=plane(lum,wall,xy[j],(xy[min(j+3,len(path)-1)]-xy[max(0,j-3)])*sp,sp,arteries)
            if s:samples.append(s)
        if not samples:continue
        la,w,ld,wp=np.median([s[:4] for s in samples],axis=0)
        ba=[s[2]/s[4] for s in samples if s[4]]
        valid=len(samples)==3 and length>=8 and np.isfinite(dist[path[-1]])
        near=samples[-1 if reverse else 0][2] if valid else None
        far=samples[0 if reverse else -1][2] if valid else None
        z,y,x=xy[len(path)//2]+off
        rows.append(dict(branch=bid,proximalLD=near,distalLD=far,BA=np.median(ba) if len(ba)>=2 else None,z=int(z+zoffset+1),y=int(y),x=int(x),length=length,tortuosity=tort,sections=len(samples),LA=la,WA=w,LD=ld,WApc=wp,Pi=np.median([s[5] for s in samples]),equivalentPi=np.pi*ld))
    d['Nbranch']=len(rows)
    if not rows:return []
    for k in ('LA','WA','LD','WApc'):d[k]=np.median([r[k] for r in rows])
    taper=[100*(1-r['distalLD']/r['proximalLD']) for r in rows if r['proximalLD']]
    ba=[r['BA'] for r in rows if r['BA'] is not None]
    if len(taper)>=5:d['Tapering']=np.median(taper)
    if len(ba)>=5:d['BA']=np.median(ba)
    fit=[(r['Pi'],np.sqrt(r['WA'])) for r in rows if 6<=r['Pi']<=20]
    d['Nfit']=len(fit)
    if len(fit)>=6:
        x,y=np.array(fit).T
        if x.min()<10<x.max() and y.var()>0:
            slope,intercept=np.polyfit(x,y,1)
            d.update(Pi10=10*slope+intercept,Slope=slope,Intercept=intercept,R2=1-(y-slope*x-intercept).var()/y.var())
    return rows

def vascular(tree,lung,sp,d):
    volumes=np.zeros(5)
    counts=[];torts=[];center=[];v=np.prod(sp)/1000
    for label,key in [(3,'ArteryML'),(4,'VeinML')]:
        m=(tree==label)&lung
        d[key]=m.sum()*v
        if not m.any():continue
        vox=np.argwhere(m)
        points=np.argwhere(skeletonize(m))
        if not len(points):raise ValueError('血管中心线提取失败')
        center.append(points*sp)
        # Sparse nearest neighbours avoid dense nearest-index arrays.
        kd=cKDTree(points*sp)
        border=ndi.binary_dilation(m,np.ones((3,3,3)))&~m
        radii=cKDTree(np.argwhere(border)*sp).query(points*sp,workers=4)[0]
        csa=np.pi*radii**2
        bins=np.searchsorted([1,5,10,15],csa,side='right')
        for chunk in np.array_split(vox,1+len(vox)//200000):
            idx=kd.query(chunk*sp,workers=4)[1]
            volumes+=np.bincount(bins[idx],minlength=5)*v
        for ids,_,tort in paths(points,sp):
            counts.append(np.median(csa[ids]));torts.append(tort)
    if not center:return
    d.update(BV1=volumes[0],BV5=volumes[:2].sum(),BV510=volumes[2],BV1015=volumes[3],BV15plus=volumes[4],BV10=volumes[:3].sum(),TBV=volumes.sum(),VFD=dimension(np.concatenate(center)))
    if np.pi*sp.min()**2>=1:d.pop('BV1')
    if counts:
        x=np.asarray(counts)
        d.update(TVC=len(x),VC5=(x<=5).sum(),VC10=(x<=10).sum(),VT=np.median(torts))
    for a,b in [('BV5','TBV'),('BV10','TBV'),('TBV','TLV'),('BV5','TLV'),('VC5','TVC'),('VC10','TVC')]:
        if d.get(b):d[a+('pc' if b=='TVC' else b)]=100*d[a]/d[b]
