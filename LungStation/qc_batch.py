"""Run standalone, without changing any JNDX measurement or input."""
import csv,json,sys
from pathlib import Path
import SimpleITK as s
import numpy as np
import preprocess as pre
import automatic

def stats(img,mask):
    x=s.GetArrayViewFromImage(img)[mask]
    return dict(TLV=len(x)*np.prod(img.GetSpacing())/1000,LAA=100.*(x<-950).mean(),MLD=float(x.mean(dtype=float)),PD15=float(np.percentile(x,15)))
def case(path,output,reference=None):
    p=json.loads((path/'input.json').read_text())
    im,ds,q=pre.read_series(p['insp'],p['uid'])
    m=automatic.read_mask(path/'anatomy.nii.gz',im)
    lung=(m>=10)&(m<=14)
    raw=stats(im,lung)
    lab=s.GetImageFromArray(lung.astype('u1'));lab.CopyInformation(im)
    pre.geometry(im,q,'standard')
    pre.kernel_policy(q,'bands' if reference else 'audit')
    img,valid=pre.normalize(im,q,'standard')
    mask=(s.GetArrayFromImage(pre.label_on(lab,img))>0)&(s.GetArrayViewFromImage(valid)>0)
    base=stats(img,mask)
    assert img.GetSize()==(448,448,416) and img.GetSpacing()==(1.,1.,1.)
    assert abs(base['TLV']/raw['TLV']-1)<.02
    q.update(case=path.name,native=raw,standard=base)
    if reference:
        corrected=pre.correct(img,valid,q,reference)
        q['corrected']=stats(corrected,mask)
    else:q['bandBefore']=pre.energies(s.GetArrayViewFromImage(img)).tolist()
    print(path.name,raw['LAA'],base['LAA'],q['bandBefore'],q.get('bandAfter'),flush=True)
    (output/(path.name+'.json')).write_text(json.dumps(q,ensure_ascii=False,indent=2),encoding='utf8')
    return q

def run():
    out=pre.BASE/'results'/'preflight'
    out.mkdir(exist_ok=True,parents=True)
    paths=sorted((pre.BASE/'results'/'JNDX').glob('CASE_*'))
    assert len(paths)==6
    rows=[case(path,out) for path in paths]
    ref=dict(name='JNDX-6 standard q25 v1',target=np.percentile([q['bandBefore'] for q in rows],25,axis=0).tolist())
    (out/'frequency_reference.json').write_text(json.dumps(ref),encoding='utf8')
    with (out/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=None
        for p in paths:
            q=case(p,out,ref)
            d={k:q[k] for k in ['case','scanner','kernel','inputSize','inputSpacing','thickness','outputSize','outputSpacing','bandBefore','bandGains','bandAfter']}
            for profile in ['native','standard','corrected']:
                d.update({profile+'_'+key:v for key,v in q[profile].items()})
            for profile in ['standard','corrected']:
                d[profile+'_delta_pp']=q[profile]['LAA']-q['native']['LAA']
            if w is None:w=csv.DictWriter(f,fieldnames=list(d));w.writeheader()
            w.writerow(d);f.flush()
if __name__=='__main__':
    run()
    from qc_report import publish
    publish()
