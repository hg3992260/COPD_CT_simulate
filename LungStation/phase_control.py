"""Compare both local reconstructions in identical physical ROIs using packaged libraries."""
from pathlib import Path
import os,hashlib,json
import numpy as np,pydicom,SimpleITK as s
import automatic,preprocess,density_protocol
root=Path(__file__).resolve().parent
work=root/'build/phase_testing'
out=root/'results/phase_testing'
def read(k):
    loc=root.parent/('吸气' if k=='IN' else '呼气')
    hs=sorted([pydicom.dcmread(f,stop_before_pixels=True) for f in loc.iterdir()],key=lambda h:h.ImagePositionPatient[2])
    im,ds,q=preprocess.read_series(str(loc))
    grid,valid=preprocess.normalize(im,q,'standard')
    native,ok=preprocess.normalize(im,dict(q),'native')
    h=hashlib.sha256(automatic.affine(grid).tobytes())
    h.update(b'lungstation-1.2')
    h.update(s.GetArrayViewFromImage(grid))
    workdir=work/'cache/qct'/h.hexdigest()
    atlas=automatic.read_mask(workdir/'anatomy.nii.gz',grid)
    lab=density_protocol.transfer(native,grid,atlas,valid,ok)
    a=s.GetArrayFromImage(native)
    ref=json.loads((out/(k+'.json')).read_text(encoding='utf8'))['data']['whole_lung']['LAA']
    assert abs(100*np.mean(a[lab>0]<-950)-ref)<1.e-7
    return im,hs,a,lab>0
if __name__=='__main__':
    i,hi,a,m=read('IN');e,he,b,n=read('EX')
    checks={k:sum(x.get(k)!=None and x.get(k)==y.get(k) for x,y in zip(hi,he)) for k in ['PatientID','StudyInstanceUID','FrameOfReferenceUID','SeriesInstanceUID','ImagePositionPatient','ImageOrientationPatient','AcquisitionDate','AcquisitionTime','AcquisitionNumber','SOPInstanceUID','PixelSpacing','SliceThickness','KVP','Exposure','SeriesTime']}
    assert i.IsSameImageGeometryAs(e,1e-4,1e-6)
    rows=[]
    for label,mask in [('Lung20',m),('F20',n),('intersection',m&n)]:
        u=a[mask].astype(float);v=b[mask].astype(float)
        rows.append(dict(roi=label,n=len(u),lung20_laa=100*(u<-950).mean(),f20_laa=100*(v<-950).mean(),
                         lung20_mld=u.mean(),f20_mld=v.mean(),lung20_sd=u.std(),f20_sd=v.std(),
                         exit_pp=100*((u<-950)&(v>=-950)).mean(),enter_pp=100*((u>=-950)&(v<-950)).mean(),
                         corr=np.corrcoef(u,v)[0,1]))
    report=dict(equal_slices=checks,maskDice=2*(m&n).sum()/(m.sum()+n.sum()),same_grid=True,roi=rows)
    print(report)
    (out/'local_fixed_roi.json').write_text(json.dumps(report,indent=2,default=float),encoding='utf8')
