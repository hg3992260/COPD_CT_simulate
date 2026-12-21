"""Check every branch of the paired analysis including independent voxel counts."""
from grid_measure import *
from density_protocol import lung_labels
from scipy import stats
import nibabel as nb
from pathlib import Path
import SimpleITK as s
import preprocess as pp

def arr(path):
    return np.asarray(nb.load(path).dataobj).T.copy(order='C')
def read(path):return json.loads(path.read_text(encoding='utf8'))
def metric_checks(obj,lab,a,sp):
    data=obj['data'];d=data['whole_lung']
    assert set(data)==set(qct.regions)
    for i,k in enumerate(qct.regions):
        m=lab>0 if i==0 else ((lab==1)|(lab==2)) if i==1 else lab>=3 if i==2 else lab==i-2
        x=a[m]
        y=data[k]
        v=np.prod(sp)/1000.
        refs=[len(x)*v,(x<-950).sum()*v,100*(x<-950).mean(),x.mean(dtype=float),np.percentile(x,15)]
        np.testing.assert_allclose([y[z] for z in ('TLV','LAAvol','LAA','MLD','PD15')],refs,rtol=1e-5,atol=.002)
        assert np.isfinite(list(y.values())).all()
    for k in ('TLV','LAAvol'):
        for subset in (qct.regions[1:3],qct.regions[3:]):
            np.testing.assert_allclose(sum(data[r][k] for r in subset),d[k],atol=.001)
    np.testing.assert_allclose([d['TBV']]*2,[d['ArteryML']+d['VeinML'],d['BV5']+d['BV510']+d['BV1015']+d['BV15plus']])
    assert d['TVC']>=d['VC10']>=d['VC5'] and d['TAC']>=d['Nbranch']==len(obj['branches'])
    fit=[r for r in obj['branches'] if 6<=r['Pi']<=20]
    assert d['Nfit']==len(fit)
    if 'Pi10' in d:
        model=stats.linregress([r['Pi'] for r in fit],np.sqrt([r['WA'] for r in fit]))
        np.testing.assert_allclose(d['Pi10'],model.intercept+10*model.slope)
    return d
def verify(p):
    task=base/p.name
    ref=read(task/'grid.json');sp=ref['inputSpacing']
    a=arr(p/'image.nii.gz')
    b=arr(task/'image.nii.gz')
    assert hashlib.sha256(b).hexdigest()==ref['sha256']
    assert b.shape==(416,448,448)
    raw=lung_labels(arr(p/'anatomy.nii.gz'))
    lab=lung_labels(arr(task/'anatomy.nii.gz'))
    # Independent axis-index lookup using NIfTI affines, without calling the transfer code.
    A=nb.load(p/'image.nii.gz').affine;B=nb.load(task/'image.nii.gz').affine
    transform=np.linalg.inv(B)@A
    assert abs(transform[:3,:3]-np.diag(np.diag(transform)[:3])).max()<1e-5
    axes=[np.floor(np.arange(a.shape[2-i])*transform[i,i]+transform[i,3]+.5).astype(int) for i in range(3)]
    assert all(min(index)>=0 and max(index)<b.shape[2-i] for i,index in enumerate(axes))
    mapped=lab[np.ix_(*axes[::-1])]
    native=metric_checks(read(p/'result.json'),raw,a,sp)
    standardized=metric_checks(read(task/'result.json'),lab,b,(1,1,1))
    opt=read(task/'mapped/result.json')
    audit=opt['qc']['insp']['labelAudit']
    mapped_out=opt['data']['whole_lung']
    check=100*np.mean(a[mapped>0]<-950)
    # Recompute oblique transforms exactly when the DICOM and stored NIfTI origin precision differs.
    if abs(check-mapped_out['LAA'])>1e-7:
        params=read(p/'input.json')
        im,ds,q=pp.read_series(params['insp'],params['uid'])
        target=s.GetImageFromArray(lab);target.SetOrigin(ref['outputOrigin']);target.SetSpacing(ref['outputSpacing'])
        mapped=s.GetArrayFromImage(pp.label_on(target,im))
    cand=metric_checks(opt,mapped,a,sp)
    np.testing.assert_allclose(standardized['LAA'],read(task/'result.json')['qc']['insp']['comparison']['whole_lung']['processed']['LAA'])
    np.testing.assert_allclose(cand['LAA'],read(task/'result.json')['qc']['insp']['comparison']['whole_lung']['native']['LAA'])
    factors=read(task/'factors.json')
    np.testing.assert_allclose(factors['combined']['laa'],read(cohort.parent/'preflight'/(p.name+'.json'))['standard']['LAA'])
    assert 'fSAD' not in cand
    assert abs(native['LAA']-audit['nativeLAA'])<1e-6
    print(p.name,'OK',round(check-mapped_out['LAA'],7),flush=True)
    (task/'checks.json').write_text(json.dumps(dict(valid=True,uniqueRegions=8,independentAffineDeltaPP=check-mapped_out['LAA'],dice=audit['lungDice'],gridHash=ref['sha256'])))
if __name__=='__main__':
    for p in sorted(cohort.glob('CASE_??')):
        if len(sys.argv)>1 and p.name not in sys.argv[1:]:continue
        stop=time.time()+800
        while not all((base/p.name/k).is_file() for k in ['mapped/result.json','result.json']) and time.time()<stop:time.sleep(2)
        try:verify(p)
        except Exception:traceback.print_exc()
