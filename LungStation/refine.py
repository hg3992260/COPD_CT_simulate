from cohort import cohort,qct
import numpy as np,nibabel as nb,json
from trees import airway
from validate_batch import save
def refine(p):
    res=json.loads((p/'result.json').read_text(encoding='utf8'))
    d=res['data']['whole_lung']
    m=nb.load(p/'tree.nii.gz')
    sp=np.array(m.header.get_zooms()[::-1],float)
    if np.pi*min(sp)**2>=1:d.pop('BV1',None)
    src=json.loads((p/'input.json').read_text())
    files=qct.sitk.ImageSeriesReader.GetGDCMSeriesFileNames(src['insp'],src['uid'])
    ds=qct.pydicom.dcmread(files[0],stop_before_pixels=True)
    sp[1:]=list(map(float,ds.PixelSpacing));sp[0]=d['Spacing']
    new={}
    rows=airway(np.asarray(m.dataobj).T.copy(),sp,new,0)
    for k in new:
        if k in d and k not in ('Pi10','Nfit','Slope','Intercept','R2'):assert np.isclose(d[k],new[k]),(k,d[k],new[k])
    d.update(new)
    res['branches']=rows
    save(p/'branches.csv',rows)
    save(p/'regions.csv',[{'region':k,**v} for k,v in res['data'].items()])
    temp=p/'revised.json'
    temp.write_text(json.dumps(res,default=float,allow_nan=False,ensure_ascii=False),encoding='utf8')
    temp.replace(p/'result.json')
    print(p.name,len(d),d.get('BA'),d.get('Tapering'),flush=True)
if __name__=='__main__':
    for p in sorted(cohort.glob('CASE_*')):refine(p)
