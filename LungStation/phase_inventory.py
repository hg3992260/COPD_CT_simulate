from pathlib import Path
import os,collections,pydicom as dic,numpy as np,json,zipfile
ROOT=Path(__file__).resolve().parent
SPECTRAL=Path(os.environ.get('LUNG_SPECTRAL',ROOT.parent/'spectral'))
local={'IN':ROOT.parent/'吸气','EX':ROOT.parent/'呼气'}
roots={**local,**{f'S{j:02}':p for j,p in enumerate(sorted(x for x in SPECTRAL.glob("*") if x.is_dir()),1)}}
if __name__=='__main__':
    groups=[]
    for label,p in roots.items():
        fs=[x for x in p.rglob('*') if x.is_file()]
        ds=collections.defaultdict(list)
        for x in fs:ds[x.parent].append(x)
        print(label,len(fs),len(ds),collections.Counter(x.suffix if len(x.suffix)<8 else '-' for x in fs).most_common(2))
        if label.startswith('S') and p.with_suffix('.zip').exists():
            with zipfile.ZipFile(p.with_suffix('.zip')) as archive:print('zip',sum(1 for x in archive.infolist() if not x.is_dir()))
        for folder,files in list(ds.items())[:40]:
            try:d=dic.dcmread(files[len(files)//2],stop_before_pixels=True)
            except Exception:continue
            if len(groups)<120:
                print(' ',len(files),*[str(d.get(k,'-')) for k in ('Modality','SeriesNumber','SeriesDescription','ImageType','SliceThickness','ConvolutionKernel','RescaleType','RescaleSlope','RescaleIntercept','KVP','BodyPartExamined','NumberOfFrames')],bool(d.get('ContrastBolusAgent')))
            if label in local:groups.append(d)
    if len(groups)==2:
        for key in ['PatientID','StudyInstanceUID','SeriesInstanceUID','FrameOfReferenceUID','AcquisitionDate','AcquisitionTime','SeriesTime','AcquisitionNumber','SeriesNumber','ProtocolName','ContentTime']:
            a,b=[d.get(key) for d in groups]
            print(key,bool(a),bool(b),'equal',a==b)
