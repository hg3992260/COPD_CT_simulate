"""Independent synthetic identity and displacement controls for the dual branch. No patient input."""
from phase_execute import spawn,work,out
from pathlib import Path
import numpy as np
import SimpleITK as sitk
from pydicom.dataset import FileDataset,FileMetaDataset
from pydicom.uid import generate_uid,ExplicitVRLittleEndian,CTImageStorage
import json
def write_ct(folder,series,vol,study,frame):
    folder.mkdir(exist_ok=True,parents=True)
    uid=generate_uid()
    for j,plane in enumerate(vol):
        sop=generate_uid()
        fm=FileMetaDataset()
        fm.MediaStorageSOPClassUID=CTImageStorage;fm.MediaStorageSOPInstanceUID=sop;fm.TransferSyntaxUID=ExplicitVRLittleEndian
        f=folder/('%03d.dcm'%j)
        d=FileDataset(str(f),{},file_meta=fm,preamble=b'\0'*128)
        d.SOPInstanceUID=sop;d.SOPClassUID=CTImageStorage
        d.PatientID='SYNTHETIC-TEST-ONLY';d.PatientName='SYNTHETIC';d.Modality='CT'
        d.StudyInstanceUID=study;d.SeriesInstanceUID=uid;d.FrameOfReferenceUID=frame
        d.SeriesDescription='SYNTHETIC '+('INSP' if series==1 else 'EXP')
        d.SeriesNumber=series;d.AcquisitionNumber=series;d.AcquisitionDate='20000101';d.AcquisitionTime='120%d00'%series
        d.InstanceNumber=j+1;d.ImageType=['ORIGINAL','PRIMARY','AXIAL']
        d.ConvolutionKernel='SYNTHETIC';d.Manufacturer='TEST';d.ManufacturerModelName='PHANTOM'
        d.Rows,d.Columns=plane.shape;d.PixelSpacing=[1.,1.];d.SliceThickness=1.;d.ImagePositionPatient=[0.,0.,float(j)];d.ImageOrientationPatient=[1,0,0,0,1,0]
        d.RescaleIntercept=0;d.RescaleSlope=1;d.RescaleType='HU';d.PhotometricInterpretation='MONOCHROME2';d.SamplesPerPixel=1
        d.BitsAllocated=16;d.BitsStored=16;d.HighBit=15;d.PixelRepresentation=1
        d.PixelData=plane.astype('<i2').tobytes();d.save_as(f,enforce_file_format=True)
def main():
    base=work/'synthetic'
    z,y,x=np.indices((48,128,128))
    body=((x-64)/62)**2+((y-64)/59)**2<1
    v=np.where(body,25,-1024)
    left=((x-92)/21)**2+((y-64)/36)**2+((z-24)/21)**2<1
    right=((x-36)/21)**2+((y-64)/36)**2+((z-24)/21)**2<1
    lung=left|right
    v[lung]=np.select([y[lung]<54,y[lung]<75],[-970,-890],default=-790)
    study,frame=generate_uid(),generate_uid()
    for num,im in [(1,v),(2,v.copy()),(3,np.roll(v,2,axis=2))]:write_ct(base/str(num),num,im,study,frame)
    expected={k:float(100*np.mean(m[lung])) for k,m in {'Normal':v>=-856,'fSAD':(v>=-950)&(v<-856),'Emph':v<-950}.items()}
    for j in (2,3):
        result=spawn('phantom_'+str(j),dict(insp=str(base/'1'),exp=str(base/str(j)),profile='native',mode='native',auto=False))
        assert result['status']=='ok',result.get('reason')
        d=result['data']['whole_lung']
        checks=dict(class_sum=sum(d[k] for k in ['Normal','Emph','fSAD','EE']),expected=expected,estimated={k:d[k] for k in expected})
        assert abs(checks['class_sum']-100)<.0001
        if j==2:
            assert abs(d['V']-100)<.01 and abs(d['Coverage']-100)<.01 and d['Folds']==0
            for k,ref in expected.items():assert abs(d[k]-ref)<.02
        print(j,d['V'],d['Coverage'],d['Folds'],checks,flush=True)
        (out/f'phantom_{j}_check.json').write_text(json.dumps(checks),encoding='utf8')
if __name__=='__main__':main()
