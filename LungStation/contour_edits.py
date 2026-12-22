"""Apply case-bound corrections to a copy of the original lung labels."""
import hashlib,json
import numpy as np
import SimpleITK as sitk
from density_protocol import audit

FORMAT='lungstation-contours-1'

def fingerprint(image,series,hu,labels):
    key=hashlib.sha256()
    key.update(json.dumps([str(series),image.GetSize(),image.GetSpacing(),image.GetDirection(),image.GetOrigin()]).encode())
    for array in (hu,labels):key.update(np.ascontiguousarray(array))
    return key.hexdigest()

def apply(original,valid,request,key,first,end):
    if not isinstance(request,dict) or request.get('format')!=FORMAT or request.get('key')!=key:
        raise ValueError('修订文件与当前影像、网格或自动分割不匹配')
    runs=request.get('runs')
    if not isinstance(runs,list):raise ValueError('缺少轮廓修订记录')
    edited=original.copy()
    area=edited.shape[1]*edited.shape[2]
    last=-1
    for row in runs:
        if not isinstance(row,list) or len(row)!=5 or not all(type(v) is int for v in row):
            raise ValueError('轮廓修订记录格式错误')
        z,start,n,old,new=row
        if not (first<=z<end and 0<=start<start+n<=area and 0<=old<=5 and 0<=new<=5 and old!=new):
            raise ValueError('修改超出分析层段或肺叶标签范围')
        if z*area+start<last:raise ValueError('修订区间重叠或乱序')
        last=z*area+start+n
        flat=slice(start,start+n)
        if not np.all(valid[z].ravel()[flat]):raise ValueError('修改包含填充区，请调整边界')
        if not np.all(original[z].ravel()[flat]==old):raise ValueError('原始分割与修订记录不一致')
        edited[z].reshape(-1)[flat]=new
    if not np.any(edited[first:end]):raise ValueError('所选范围内肺区已全部清除')
    if not np.all(np.isin(np.unique(original),np.unique(edited))):raise ValueError('不能清除完整肺叶，请核对修改')
    return edited

def revise(img,ds,hu,labels,display,support,q,request,first,end):
    series=ds.get('SeriesInstanceUID','')
    if (q.get('lobeModel') or {}).get('primary')=='fine':series=str(series)+'|291'
    key=fingerprint(img,series,hu,labels)
    info=dict(format=FORMAT,key=key,runs=[])
    if request is None:return labels,display,info
    corrected=apply(labels,sitk.GetArrayViewFromImage(support),request,key,first,end)
    if not request['runs']:return labels,display,info
    info['runs']=request['runs']
    changed=corrected!=labels
    sl=slice(first,end)
    a=audit(hu[sl],labels[sl],corrected[sl],img.GetSpacing())
    q['manualContour']=dict(voxels=int(changed.sum()),slices=sorted({row[0]+1 for row in info['runs']}),
        baselineLAA=a['nativeLAA'],editedLAA=a['mappedLAA'],deltaPP=a['delta_pp'],
        deltaML=a['gainedML']-a['lostML'])
    if display is not None:
        # Explicit edits take priority over display smoothing.
        display=display.copy()
        display[changed]=corrected[changed]
        previous=q.get('refinement')
        if previous:
            updated=audit(hu,corrected,display,img.GetSpacing())
            previous.update(updated,changed=int(np.count_nonzero(corrected!=display)),
                            deltaML=updated['gainedML']-updated['lostML'])
            q['warnings']=[t for t in q['warnings'] if not t.startswith('边界调整后 LAA')]
            if abs(updated['delta_pp'])>.1 or min(updated['lobeDice'])<.98:
                q['warnings'].append('修订后的显示轮廓与定量轮廓有差异，请复核')
    return corrected,display,info
