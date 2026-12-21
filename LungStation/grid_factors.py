"""2x2 within-scan experiment. Use only the original segmentation in this step."""
import numpy as np
from grid_run import cohort,base,pp,s,automatic,json,sys
from scipy import ndimage as ndi
def pct(x,t=-950):
    return np.count_nonzero(x<t)*100./x.size

def summarize(x):
    return dict(laa=pct(x),mean=float(x.mean(dtype=float)),sd=float(x.std(dtype=float)),
                pd15=float(np.percentile(x,15)),near=float(100*np.mean((x>=-970)&(x<-930))),
                thresholds={str(t):pct(x,t) for t in (-970,-950,-930,-910)},
                bins=np.histogram(x,bins=np.arange(-1200,-499,5))[0].tolist(),count=len(x))
def run(p):
    out=base/p.name
    params=json.loads((p/'input.json').read_text())
    img,ds,q=pp.read_series(params['insp'],params['uid'])
    a=s.GetArrayFromImage(img)
    if 'paddingHU' in q:raise ValueError('explicit padding needs support handling for this ablation')
    target=pp.geometry(img,q,'standard')
    seg=automatic.read_mask(p/'anatomy.nii.gz',img)
    native=(seg>=10)&(seg<=14)
    reg=s.GetImageFromArray(native.astype('u1'));reg.CopyInformation(img)
    mask=s.GetArrayFromImage(pp.sample(reg,target,True)).astype(bool)
    def pick(image,nn=False):
        res=s.Resample(image,*[target[0],s.Transform(),s.sitkNearestNeighbor if nn else s.sitkLinear,*target[1:],-1024.,s.sitkFloat32])
        return s.GetArrayViewFromImage(res)[mask]
    orig=a[native]
    near=pick(img,True)
    linear=pick(img)
    sig=json.loads((out/'grid.json').read_text(encoding='utf8'))['antiAliasSigmaPx']
    ndi.gaussian_filter(a,sig[::-1],output=a,mode='nearest',truncate=3)
    filtered=s.GetImageFromArray(a);filtered.CopyInformation(img)
    gauss=pick(filtered,True)
    combined=pick(filtered)
    check=automatic.read_mask(out/'image.nii.gz',pp.sample(reg,target,True))[mask]
    np.testing.assert_array_equal(combined,check)
    rawcase=json.loads((p/'result.json').read_text(encoding='utf8'))['data']['whole_lung']
    assert abs(pct(orig)-rawcase['LAA'])<1e-6
    n,l,g,c=map(pct,[near,linear,gauss,combined])
    before=near<-950;after=combined<-950
    record=dict(case=p.name,sigma=sig,raw=summarize(orig),nearest=summarize(near),
        linear=summarize(linear),filtered=summarize(gauss),combined=summarize(combined),
        sampling=n-pct(orig),filter_effect=(g-n+c-l)/2,interpolation_effect=(l-n+c-g)/2,
        interaction=c-l-g+n,exit_pp=100*np.mean(before&~after),enter_pp=100*np.mean(~before&after),
        lost_share=100*np.mean(~after[before]),crossed_up=int(np.sum(before&~after)),crossed_down=int(np.sum(~before&after)))
    assert abs(record['enter_pp']-record['exit_pp']-(c-n))<1e-8
    (out/'factors.json').write_text(json.dumps(record,indent=2,default=float))
    print(p.name,*[round(x,4) for x in (pct(orig),n,l,g,c,record['exit_pp'],record['enter_pp'])],flush=True)

if __name__=='__main__':
    for p in sorted(cohort.glob('CASE_??')):
        if len(sys.argv)==1 or p.name in sys.argv[1:]:run(p)
