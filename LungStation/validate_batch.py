"""Independent remeasurement on saved model outputs and comparisons with previous masks."""
from pathlib import Path
import csv,json,sys,time
import nibabel as nb,numpy as np
from scipy import stats,ndimage as ndi
from cohort import cohort,qct
import pydicom
def read(f):
    with f.open(encoding='utf-8-sig') as src:return list(csv.DictReader(src))
def save(f,rows):
    with f.open('w',encoding='utf-8-sig',newline='') as dst:
        w=csv.DictWriter(dst,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def validate(p):
    case=p.name
    res=json.loads((p/'result.json').read_text(encoding='utf8'))
    allr=res['data'];d=allr['whole_lung'];b=res['branches']
    checks=[]
    def check(k,meas,ref,kind='独立复算',area='whole_lung',tol=1e-4):
        diff=float(meas)-float(ref)
        state='历史对照' if kind.startswith('历史') else '通过' if abs(diff)<=tol else '不符'
        checks.append(dict(case=case,region=area,key=k,output=meas,reference=ref,difference=diff,method=kind,status=state))
    im=nb.load(p/'image.nii.gz')
    def arr(f):
        m=nb.load(f)
        assert m.shape==im.shape and np.allclose(m.affine,im.affine,rtol=0,atol=.001)
        return np.asarray(m.dataobj).T.copy()
    a=arr(p/'image.nii.gz');seg=arr(p/'anatomy.nii.gz');tree=arr(p/'tree.nii.gz')
    src=json.loads((p/'input.json').read_text())
    fn=qct.sitk.ImageSeriesReader.GetGDCMSeriesFileNames(src['insp'],src['uid'])
    ds=pydicom.dcmread(fn[0],stop_before_pixels=True)
    last=pydicom.dcmread(fn[-1],stop_before_pixels=True)
    dz=abs(float(ds.ImagePositionPatient[2])-float(last.ImagePositionPatient[2]))/(len(fn)-1)
    dx,dy=map(float,ds.PixelSpacing)
    v=dx*dy*dz/1000
    check('Spacing',d['Spacing'],dz);check('SliceThickness',d['SliceThickness'],ds.SliceThickness)
    check('planes',a.shape[0],len(fn))
    for ix in [0,len(fn)//2,len(fn)-1]:
        raw=pydicom.dcmread(fn[ix])
        hu=raw.pixel_array.astype(float)*float(raw.RescaleSlope)+float(raw.RescaleIntercept)
        check('HU_'+str(ix),np.abs(a[ix]-hu).max(),0)
    whole=(seg>=10)&(seg<=14)
    hist={x['region']:x for x in read(qct.root/'cohort_lobe_metrics_long.csv') if x['case_id']==case}
    overlaps=[]
    def overlap(k,f,m):
        old=arr(f)>0
        dice=2*(old&m).sum()/(old.sum()+m.sum())
        overlaps.append(dict(case=case,mask=k,dice=dice,old_ml=old.sum()*v,new_ml=m.sum()*v))
    for j,r in enumerate(qct.regions):
        m=whole if j==0 else ((seg==10)|(seg==11)) if j==1 else ((seg>=12)&(seg<=14)) if j==2 else seg==j+7
        x=a[m];y=allr[r]
        if j>=3:
            side,pos,_=r.split('_')
            overlap(r,qct.root/'lobe_masks'/(case+'_lobes')/f'lung_{pos}_lobe_{side}.nii.gz',m)
        h=np.histogram(x,bins=np.linspace(-1024,1024,129))[0]
        for k,ref in dict(TLV=len(x)*v,LAAvol=np.count_nonzero(x<-950)*v,LAA=100*np.count_nonzero(x<-950)/len(x),MLD=x.mean(dtype=float),PD15=np.quantile(x,.15),HAA=100*np.mean((x<=-250)&(x>=-600)),Texture=stats.entropy(h,base=2)).items():
            check(k,y[k],ref,area=r,tol=.002)
        for k,key in [('TLV','lung_ml'),('LAA','laa950_pct'),('LAAvol','laa950_ml')]:
            check(k,y[k],hist[r][key],'历史区域表',r)
    for k in ('TLV','LAAvol'):
        for group in [qct.regions[1:3],qct.regions[3:]]:
            check(k,d[k],sum(allr[r][k] for r in group),'分区守恒')
    lobes=[allr[k] for k in qct.regions[3:]]
    check('Hetero',d['Hetero'],np.std([r['LAA'] for r in lobes]))
    check('UpperLower',d['UpperLower'],sum(lobes[i]['LAA']*s/2 for i,s in [(0,1),(1,-1),(2,1),(4,-1)]))
    ul=lambda ix:sum(lobes[j]['LAAvol'] for j in ix)/sum(lobes[j]['TLV'] for j in ix)
    check('ULratio',d['ULratio'],ul([0,2])/ul([1,4]))
    lab,n=ndi.label(whole&(a<-950));sizes=np.bincount(lab.ravel())[1:];del lab
    check('Clusters',d['Clusters'],n);check('MaxCluster',d['MaxCluster'],v*sizes.max())
    check('ClusterMedian',d['ClusterMedian'],np.median(sizes)*v)
    xs,ns=np.unique(sizes[sizes>=3],return_counts=True)
    check('Dvalue',d['Dvalue'],-stats.linregress(np.log(xs),np.log(ns.sum()-np.cumsum(ns)+ns)).slope)
    for tag,k in [(1,'LumenML'),(2,'WallML'),(3,'ArteryML'),(4,'VeinML')]:
        m=tree==tag
        if tag>=3:m&=whole
        check(k,d[k],m.sum()*v)
        if tag<3:overlap(k,qct.root/'airway_masks'/case/('lung_airways.nii.gz' if tag==1 else 'lung_airways_wall.nii.gz'),m)
    prior=next(x for x in read(qct.root/'airway_branch_metrics/airway_pi10_summary.csv') if x['case_id']==case)
    for k,col in [('Pi10','pi10_mm'),('Slope','pi10_slope'),('R2','pi10_r2'),('Nfit','fit_branches'),('Nbranch','valid_branches')]:
        check(k,d[k],prior[col],'历史分支表（不同取样）')
    for k in ('LA','WA','WApc','LD'):check(k,d[k],np.median([r[k] for r in b]),'分支汇总')
    check('BA',d['BA'],np.median([r['BA'] for r in b if r['BA'] is not None]),'候选配对汇总')
    check('Tapering',d['Tapering'],np.median([100*(r['proximalLD']-r['distalLD'])/r['proximalLD'] for r in b if r['proximalLD']]),'分支汇总')
    check('Nbranch',d['Nbranch'],len(set(x['branch'] for x in b)))
    fit=[x for x in b if 6<=x['Pi']<=20]
    check('Nfit',d['Nfit'],len(fit))
    reg=stats.linregress([r['Pi'] for r in fit],np.sqrt([r['WA'] for r in fit]))
    for k,ref in dict(Pi10=reg.intercept+10*reg.slope,Slope=reg.slope,Intercept=reg.intercept,R2=reg.rvalue**2).items():check(k,d[k],ref,'独立回归')
    check('TBV',d['TBV'],d['ArteryML']+d['VeinML'],'动静脉容积守恒')
    check('TBV',d['TBV'],d['BV5']+d['BV510']+d['BV1015']+d['BV15plus'],'分箱守恒')
    check('BV10',d['BV10'],d['BV5']+d['BV510'])
    for num,den in [('BV5','TBV'),('BV10','TBV'),('TBV','TLV'),('BV5','TLV'),('VC5','TVC'),('VC10','TVC')]:
        check(num+('pc' if den=='TVC' else den),d[num+('pc' if den=='TVC' else den)],100*d[num]/d[den])
    if 'ESMlevel' in d:
        z=d['ESMlevel']-1
        x=a[z][np.isin(seg[z],[86,87])]
        check('ESMCSA',d['ESMCSA'],len(x)*dx*dy/100)
        check('ESMhu',d['ESMhu'],x.mean())
        check('IMAT',d['IMAT'],np.count_nonzero((x>=-190)&(x<=-30))*dx*dy/100)
        check('MFF',d['MFF'],100*d['IMAT']/d['ESMCSA'])
    for k,ok in dict(TAC=d['TAC']>=len(b)>0,TVC=d['TVC']>=d['VC10']>=d['VC5']>0,VC10=d['VC10']<=d['TVC'],VC5=d['VC5']<=d['VC10'],Tortuosity=d['Tortuosity']>=1,VT=d['VT']>=1,AirwayFD=0<d['AirwayFD']<3,VFD=0<d['VFD']<3,MainLumenML=0<d['MainLumenML']<=d['LumenML'],AirwaySurface=d['AirwaySurface']>0,CPRatio=d['CPRatio']>=0,ESMlevel=0<d['ESMlevel']<=len(a)).items():
        check(k,int(ok),1,'范围或顺序检查')
    if 'Noise' in d:check('Noise',int(d['Noise']>0),1,'范围或顺序检查')
    for k in ['BV5','BV510','BV1015','BV15plus']:check(k,int(0<=d[k]<=d['TBV']),1,'范围与总体守恒')
    save(p/'validation.csv',checks);save(p/'overlap.csv',overlaps)
    print(case,len(checks),[(c['key'],c['difference']) for c in checks if c['status']=='不符'],min(r['dice'] for r in overlaps),flush=True)
if __name__=='__main__':
    for p in sorted(cohort.glob('CASE_*')):
        if len(sys.argv)>1 and p.name not in sys.argv[1:]:continue
        for _ in range(300):
            if (p/'result.json').exists():break
            time.sleep(2)
        validate(p)
