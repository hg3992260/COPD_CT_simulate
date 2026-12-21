from phase_inventory import *
from phase_execute import out,work
import preprocess as pp
from concurrent.futures import ThreadPoolExecutor
import time
keys='SpecificCharacterSet PatientID StudyInstanceUID SeriesInstanceUID FrameOfReferenceUID SOPInstanceUID ImageType Modality ConvolutionKernel ReconstructionAlgorithm SliceThickness SpacingBetweenSlices RescaleSlope RescaleIntercept RescaleType Rows Columns PixelSpacing PixelPaddingValue PixelPaddingRangeLimit ImageOrientationPatient ImagePositionPatient AcquisitionTime AcquisitionDate AcquisitionNumber AcquisitionDateTime SeriesTime SeriesNumber ProtocolName BodyPartExamined SeriesDescription KVP Manufacturer ManufacturerModelName NumberOfFrames CTDIvol ContrastBolusAgent LossyImageCompression InstanceNumber SliceLocation'.split()
def read(x):
    try:return dic.dcmread(x,stop_before_pixels=True,specific_tags=keys)
    except Exception:return None
def scan(label):
    folder=roots[label]
    files=sorted(x for x in folder.rglob('*') if x.is_file())
    zipmatch=None
    if label.startswith('S'):
        with zipfile.ZipFile(folder.with_suffix('.zip')) as archive:
            zipmatch=sorted([f.file_size for f in archive.infolist() if not f.is_dir()])==sorted(f.stat().st_size for f in files)
    groups=collections.defaultdict(list)
    with ThreadPoolExecutor(4) as pool:
        for d in pool.map(read,files):
            if d is not None:groups[d.get('SeriesInstanceUID','')].append(d)
    print(label,time.strftime('%H:%M:%S'),len(files),len(groups),'zip size match',zipmatch,flush=True)
    series=[]
    def val(d,k):return str(d.get(k,'') or '')
    for uid,hs in sorted(groups.items(),key=lambda x:int(x[1][0].get('SeriesNumber',-1) or -1)):
        d=hs[0]
        rec={k:val(d,k) for k in 'SeriesNumber SeriesDescription ProtocolName ImageType Modality BodyPartExamined KVP SliceThickness ConvolutionKernel RescaleType'.split()}
        rec['contrast']=bool(d.get('ContrastBolusAgent'))
        rec['count']=len(hs)
        rec['uid']=uid
        rec['parent']=str(Path(d.filename).parent)
        rec['study']=val(d,'StudyInstanceUID')
        rec['patient']=val(d,'PatientID')
        rec['frame']=val(d,'FrameOfReferenceUID')
        rec['time']=val(d,'AcquisitionTime')
        rec['times']=sorted(set(val(h,'AcquisitionTime') for h in hs))
        rec['acqnum']=sorted(set(val(h,'AcquisitionNumber') for h in hs))
        rec['date']=val(d,'AcquisitionDate')
        try:
            order,q=pp.inspect(hs)
            rec['q']=q
            rec['time']=val(hs[order[0]],'AcquisitionTime')
            rec['z']=[round(float(hs[j].ImagePositionPatient[2]),3) for j in order]
        except Exception as e:rec['problem']=str(e)
        if label in ('IN','EX') or rec['BodyPartExamined'] in ('LUNG','CHEST','THORAX') or any(t in rec['SeriesDescription'].lower() for t in ['lung','chest','thorax','肺','胸','insp','exp']):
            print(' ',rec['SeriesNumber'],rec['count'],rec['SeriesDescription'],rec['BodyPartExamined'],rec['ConvolutionKernel'],rec['SliceThickness'],len(rec['times']),rec.get('problem',''),flush=True)
        series.append(rec)
    data=dict(label=label,files=len(files),read=sum(len(v) for v in groups.values()),zipmatch=zipmatch,series=series)
    (work/(label+'-index.json')).write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
if __name__=='__main__':
    work.mkdir(exist_ok=True,parents=True)
    for label in ['IN','EX','S06']+[k for k in roots if k.startswith('S') and k!='S06']:scan(label)
