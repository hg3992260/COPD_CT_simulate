"""Diagnostic controls on the new ON prediction only. Run outside the application."""
from paired15 import base,read,save,sitk,np,pp,dp,auto,Path
import itertools
from scipy import ndimage as ndi
from cold15 import install
from lobe_refine import basis
name='CASE_04'
dest=base/name
p=read(Path('results/JNDX',name,'input.json'))
im,ds,meta=pp.read_series(p['insp'],p['uid'])
hu=sitk.GetArrayViewFromImage(im)
v=np.prod(im.GetSpacing())/1000
proof=read(dest/'on/proof.json')
src=next(x for x in proof['inferences'] if x['folder']!=next(y for y in proof['inferences'] if y['name']=='tree')['folder'])
path=Path('build/offline',proof['profile'],'offline-cache/qct',src['folder'],'anatomy.nii.gz')
qc=read(dest/'on/output.json')['qc']['insp']
grid=sitk.Image(qc['outputSize'],sitk.sitkUInt8)
grid.SetOrigin(qc['outputOrigin']);grid.SetSpacing(qc['outputSpacing']);grid.SetDirection(qc['outputDirection'])
valid=im==im
if 'paddingHU' in meta:
    lo,hi=meta['paddingHU']
    valid=(im<lo)|(im>hi)
atlas=auto.read_mask(path,grid)
support=pp.label_on(valid,grid)
start=dp.transfer(im,grid,atlas,support,valid)
source=dp.lung_labels(atlas)
source[sitk.GetArrayViewFromImage(support)==0]=0
end=np.load(dest/'on/lobes.npy',mmap_mode='r')
summary=read(dest/'audit.json')['fixed']
layers=summary['slices']
partitions={}
rows=[]
for z,row in enumerate(layers):
    if not row[0] and not row[2]:continue
    m=start[z]>0
    prev,nxt=start[z-1]>0,start[z+1]>0
    ident=(np.array_equal(m,prev),np.array_equal(m,nxt))
    if all(ident):kind='前后相同'
    elif not any(ident):kind='前后均不同'
    else:kind='相邻层较小' if (nxt if ident[0] else prev).sum()<m.sum() else '相邻层较大或等大'
    parts=partitions.setdefault(kind,[0,0,0,0,0,0])
    for i,s in enumerate([1,*row[4:8],row[-1]]):parts[i]+=s
    rows.append([z+1,kind,int(prev.sum()),int(m.sum()),int(nxt.sum()),*row[4:8],row[-1]])
exact=int(sum(np.array_equal(source[i-1],source[i]) for i in range(1,len(source)) if source[i].any()))
print('Plateaus',exact,partitions)
# Hold edge support, votes, validity and physical transform constant. Sample the source at voxel centers or on the eight subvoxels.
edge=(ndi.maximum_filter(start,3)!=ndi.minimum_filter(start,3))&(sitk.GetArrayViewFromImage(valid)>0)
ix=np.array(np.nonzero(edge))
inv=np.linalg.inv(basis(grid))
T=inv@basis(im)
O=inv@(np.array(im.GetOrigin())-grid.GetOrigin())
center=(T@ix+O[:,None]).astype('f')
offsets=np.asarray(list(itertools.product([-.25,.25],repeat=3)))@T.T
assert np.allclose(T,np.diag(np.diag(T))) and np.isclose(T[0,0],1) and np.isclose(O[0],round(O[0]))
def calc(sigma,offsets):
    total=np.zeros(ix.shape[1],'f')
    for i,roi in enumerate(ndi.find_objects(source,max_label=5),1):
        if not roi:continue
        lo=np.maximum(0,np.array([s.start for s in roi])-5)
        hi=np.minimum(source.shape,np.array([s.stop for s in roi])+5)
        crop=tuple(map(slice,lo,hi))
        channel=ndi.gaussian_filter((source[crop]==i).astype('f'),sigma,mode='nearest')
        ids=np.flatnonzero(((center>=lo[:,None]-1)&(center<=hi[:,None])).all(axis=0))
        for j in range(0,len(ids),150000):
            sub=ids[j:j+150000]
            pos=center[:,sub]-lo[:,None]
            temp=np.zeros(len(sub),'f')
            for delta in offsets:temp+=ndi.map_coordinates(channel,pos+delta[:,None],order=1,mode='nearest')
            total[sub]+=temp
    mask=start>0
    mask[tuple(ix)]=total>=len(offsets)/2
    return mask
variants={}
for label,sig,off in [('center',0.,np.zeros((1,3))),('sampling',0.,offsets),('smooth',.55,np.zeros((1,3))),('plane',(0,.55,.55),offsets*[0,1,1]),('both',.55,offsets)]:
    m=calc(sig,off)
    if label=='both':assert np.array_equal(m,end>0)
    laa=float(100*np.mean(hu[m]<-950))
    variants[label]=dict(LAA=laa,delta=laa-summary['old'],volML=float((m.sum()-summary['counts'][0])*v))
    print(label,variants[label],flush=True)
save(dest/'controls.json',dict(exact=exact,groups=partitions,rows=rows,variants=variants))
