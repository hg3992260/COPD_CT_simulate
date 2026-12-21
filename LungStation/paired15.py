"""Independent voxel accounting for the new installed-EXE runs. No earlier segmentation inputs."""
import json,sys,time,hashlib,math,base64,zlib,traceback
from pathlib import Path
import numpy as np
import pydicom
import SimpleITK as sitk
from scipy import ndimage as ndi
from scipy.stats import linregress
import preprocess as pp,automatic as auto,density_protocol as dp
from cold15 import base,save,digest
areas=['whole_lung','left_lung','right_lung','left_upper_lobe','left_lower_lobe','right_upper_lobe','right_middle_lobe','right_lower_lobe']
def read(f):return json.loads(Path(f).read_text(encoding='utf8'))
def reg(l,i):
    return [lambda:l>0,lambda:(l>0)&(l<=2),lambda:l>=3][i]() if i<3 else l==i-2
def near(a,b):assert abs(float(a)-float(b))<1e-6,(a,b)
def audit_actual(res,labels,hu,v):
    d=res['data']
    assert len(d)==8
    for i,k in enumerate(areas):
        x=hu[reg(labels,i)]
        low=np.count_nonzero(x<-950)
        near(x.size*v,d[k]['TLV'])
        near(low*v,d[k]['LAAvol'])
        near(100*low/x.size,d[k]['LAA'])
        near(np.percentile(x,15),d[k]['PD15'])
        assert abs(float(np.mean(x,dtype=float))-d[k]['MLD'])<.01
    w=d[areas[0]]
    for key in ['TLV','LAAvol']:
        for group in (areas[1:3],areas[3:]):near(w[key],sum(d[k][key] for k in group))
    near(w['ArteryML']+w['VeinML'],w['TBV'])
    near(sum(w[k] for k in ['BV5','BV510','BV1015','BV15plus']),w['TBV'])
    fit=[r for r in res['branches'] if 6<=r['Pi']<=20]
    assert w['Nfit']==len(fit) and w['Nbranch']==len(res['branches'])
    line=linregress([r['Pi'] for r in fit],np.sqrt([r['WA'] for r in fit]))
    near(w['Pi10'],line.intercept+10*line.slope)
def account(start,end,hu,v):
    # Columns are before/after lung count and low count, added, newly low, lost, removed low and inter-lobe reassignments.
    iz=[]
    for a,b,h in zip(start,end,hu):
        x=a>0;y=b>0;l=h<-950
        added=y&~x;lost=x&~y
        iz.append([int(np.count_nonzero(m)) for m in (x,x&l,y,y&l,added,added&l,lost,lost&l,x&y&(a!=b))])
    tot=[int(t) for t in np.sum(iz,axis=0)]
    n,l,m,r,g,u,s,w,internal=tot
    assert n+g-s==m and l+u-w==r
    p=l/n
    def contribution(g,u,s,w):return 100*((u-w)-p*(g-s))/m
    delta=100*r/m-100*p
    for row in iz:row.append(contribution(*row[4:8]))
    near(sum(row[-1] for row in iz),delta)
    summary=dict(counts=tot,old=100*p,new=100*r/m,delta=delta,volML=(g-s)*v,lowML=(u-w)*v,
                 lowEffect=100*(u-w)/m,volumeEffect=-100*p*(g-s)/m,
                 gainEffect=contribution(g,u,0,0),lossEffect=contribution(0,0,s,w),slices=iz)
    add=(start==0)&(end!=0)
    drop=(start!=0)&(end==0)
    bins=[-np.inf,-1000,-975,-950,-925,-900,-800,-600,-250,np.inf]
    for key,z,other in [('add',add,start),('drop',drop,end)]:
        h=hu[z]
        summary[key]=dict(hist=np.histogram(h,bins=bins)[0].tolist(),
                          pct=np.percentile(h,[5,25,50,75,95]).tolist() if h.size else [],
                          exact950=int(np.count_nonzero(h==-950)))
        if h.size:
            edge=ndi.maximum_filter(other,size=3)
            summary[key]['adjacent']=int(np.count_nonzero(edge[z]))
            del edge
    byleaf=[]
    for i in range(1,6):
        a=add&(end==i);b=drop&(start==i)
        counts=[int(a.sum()),int((hu[a]<-950).sum()),int(b.sum()),int((hu[b]<-950).sum())]
        byleaf.append([*counts,contribution(*counts)])
    near(sum(t[-1] for t in byleaf),delta)
    summary['byLobe']=byleaf
    return summary
def run(name):
    dest=base/name
    p=read(Path('results/JNDX',name,'input.json'))
    im,ds,meta=pp.read_series(p['insp'],p['uid'])
    hu=sitk.GetArrayViewFromImage(im)
    size=im.GetSize()
    v=float(np.prod(im.GetSpacing())/1000)
    assert np.array_equal(hu,hu.astype('<i2'))
    # Match source instances to oriented CT planes by their physical position, not filename.
    instances=[None]*len(hu)
    for f in sitk.ImageSeriesReader.GetGDCMSeriesFileNames(p['insp'],p['uid']):
        hdr=pydicom.dcmread(f,stop_before_pixels=True,specific_tags=['InstanceNumber','ImagePositionPatient'])
        pos=tuple(map(float,hdr.ImagePositionPatient))
        z=im.TransformPhysicalPointToIndex(pos)[2]
        assert 0<=z<len(hu) and instances[z] is None
        instances[z]=[str(hdr.get('InstanceNumber','')),pos[2]]
    assert all(instances)
    audits=[];refs=[];actual=[];sources=[]
    for mode in ['off','on']:
        path=dest/mode
        res=read(path/'output.json')
        proof=read(path/'proof.json')
        assert proof['labelHash']==digest(path/'lobes.npy')
        assert proof['emptyAtStart'] and proof['case']==name
        loc=Path('build/offline',proof['profile'],'offline-cache/qct')
        tree=next(x for x in proof['inferences'] if x['name']=='tree')['folder']
        standard=next(x for x in proof['inferences'] if x['folder']!=tree)['folder']
        sources.append((loc/tree,loc/standard))
        assert tuple(res['stack']['shape'])==hu.shape
        assert np.allclose(res['stack']['spacing'],im.GetSpacing()[::-1])
        original=sitk.ReadImage(str(loc/tree/'image.nii.gz'))
        moved=sitk.GetArrayViewFromImage(original)
        if 'paddingHU' in meta:
            lo,hi=meta['paddingHU']
            mask=(hu<lo)|(hu>hi)
            assert np.array_equal(moved[mask],hu[mask])
        else:assert np.array_equal(moved,hu)
        del original,moved
        lab=np.load(path/'lobes.npy',mmap_mode='r')
        audit_actual(res,lab,hu,v)
        actual.append(lab)
        qc=res['qc']['insp']
        # Reconstruct the nearest-neighbour reference from this pass only.
        grid=sitk.Image(qc['outputSize'],sitk.sitkUInt8)
        grid.SetOrigin(qc['outputOrigin']);grid.SetSpacing(qc['outputSpacing']);grid.SetDirection(qc['outputDirection'])
        valid=im==im
        if 'paddingHU' in meta:valid=(im<lo)|(im>hi)
        atlas=auto.read_mask(loc/standard/'anatomy.nii.gz',grid)
        ref=dp.transfer(im,grid,atlas,pp.label_on(valid,grid),valid)
        refs.append(ref)
        if mode=='off':assert np.array_equal(ref,lab)
        else:
            info=qc['refinement']
            near(100*(hu[ref>0]<-950).mean(),info['nativeLAA'])
            near(100*(hu[lab>0]<-950).mean(),info['mappedLAA'])
            assert np.count_nonzero(lab!=ref)==info['changed']
        audits.append(proof)
        del atlas,valid
    assert audits[0]['profile']!=audits[1]['profile']
    a,b=actual
    c=refs[1]
    network={}
    for key,j,file in [('native',0,'anatomy'),('grid',1,'anatomy'),('vessels',0,'tree')]:
        first,second=[auto.read_mask(row[j]/(file+'.nii.gz'),im if j==0 else grid) for row in sources]
        network[key]=int(np.count_nonzero(first!=second))
        if j==1:network['gridLobes']=int(np.count_nonzero(dp.lung_labels(first)!=dp.lung_labels(second)))
        del first,second
    raw=account(a,b,hu,v)
    same=account(c,b,hu,v)
    repeat=account(a,c,hu,v)
    near(raw['delta'],same['delta']+repeat['delta'])
    near(same['delta'],info['delta_pp'])
    record=dict(name=name,size=list(size),spacing=im.GetSpacing(),voxel=v,instances=instances,
                actual=raw,fixed=same,repeat=repeat,network=network,proof=audits)
    print('VERIFIED',name,raw['delta'],same['delta'],repeat['delta'],network,flush=True)
    data=base/'view'/name
    data.mkdir(exist_ok=True,parents=True)
    for z in range(0,len(hu),8):
        frames=[]
        for i in range(z,min(len(hu),z+8)):
            packed=(a[i]+6*b[i]+36*c[i]).astype('u1')
            assert np.array_equal(packed//36,c[i]) and np.array_equal(packed%6,a[i]) and np.array_equal(packed//6%6,b[i])
            payload=hu[i].astype('<i2').tobytes()+packed.tobytes()
            compressed=zlib.compress(payload,2)
            assert zlib.decompress(compressed)==payload
            frames.append(base64.b64encode(compressed).decode('ascii'))
        (data/(str(z//8)+'.js')).write_text('receive("'+name+'",'+str(z//8)+','+json.dumps(frames)+')',encoding='ascii')
    save(dest/'audit.json',record)
    print('READY',name,len(hu),flush=True)
if __name__=='__main__':
    for n in [4,1,2,3,5,6]:
        name='CASE_%02d'%n
        if len(sys.argv)>1 and name not in sys.argv[1:]:continue
        if (base/name/'audit.json').exists():continue
        while not (base/name/'on/proof.json').exists():
            if 'END' in Path('logs/cold15.txt').read_text(errors='replace'):break
            time.sleep(6)
        try:run(name)
        except Exception:traceback.print_exc()
