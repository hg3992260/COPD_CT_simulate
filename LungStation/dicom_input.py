"""Select axial source series in a single CT study. Ignore scouts and reconstructions with fewer planes."""
from pathlib import Path
import os
import numpy as np,SimpleITK as sitk,pydicom

def candidates(folder):
    for directory,_,files in os.walk(folder):
        if len(files)<3:continue
        for uid in sitk.ImageSeriesReader.GetGDCMSeriesIDs(directory) or []:
            paths=sitk.ImageSeriesReader.GetGDCMSeriesFileNames(directory,uid)
            if len(paths)<3:continue
            ds=pydicom.dcmread(paths[0],stop_before_pixels=True)
            if ds.get('Modality')!='CT' or 'LOCALIZER' in ds.get('ImageType',[]):continue
            if not ds.get('ImageOrientationPatient'):continue
            normal=np.cross(*np.array(ds.ImageOrientationPatient,float).reshape(2,3))
            if abs(normal[2])<.90:continue
            yield len(paths),directory,uid,ds

def choose(folder):
    rows=list(candidates(folder))
    if not rows:raise ValueError('没有发现可用轴位 CT 序列')
    if len({(r[3].get('PatientID'),r[3].StudyInstanceUID) for r in rows})!=1:
        raise ValueError('包含多名患者或多次检查，请打开单例或在 Atlas 指定序列')
    rows.sort(key=lambda r:-r[0])
    if len(rows)>1 and rows[1][0]>.9*rows[0][0]:
        raise ValueError('存在多套相近层数的轴位 CT，请在 Atlas 指定序列')
    return rows[0]
