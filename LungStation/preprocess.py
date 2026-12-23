"""CT preflight and physical-space standardisation. No writes to source DICOM."""
from pathlib import Path
import itertools,json
import numpy as np
import pydicom
import SimpleITK as sitk
from scipy import ndimage as ndi
import source_qc as src

BASE=Path(__file__).resolve().parent
PROFILES={'standard':((1.,1.,1.),(448,448,416)),
          'fine':((.85,.85,1.),(512,512,416)),
          'wide':((1.,1.,1.),(512,512,512))}
FILL=-1024.
VERSION='QCT-QC-1.0'
def vector(ds,key,n):
    a=np.asarray(ds.get(key,[]),dtype=float)
    if a.shape!=(n,) or not np.isfinite(a).all():raise ValueError('缺失或无效的 DICOM 字段 '+key)
    return a

def inspect(headers,force=False):
    if any(int(h.get('NumberOfFrames',1))!=1 for h in headers):
        raise ValueError('NumberOfFrames (0028,0008) 不为 1，当前仅支持单帧 CT，请导出每层一个文件的序列')
    if len(headers)<3:raise ValueError('序列不足三层，请将同一序列的切片放在同一目录')
    ds=headers[0]
    orient=vector(ds,'ImageOrientationPatient',6)
    normal=np.cross(*orient.reshape(2,3))
    if abs(normal[2])<.9 or not np.allclose(orient.reshape(2,3)@orient.reshape(2,3).T,np.eye(2),atol=1e-4):
        raise ValueError('需要轴位 CT，方向余弦异常或倾角过大')
    px=vector(ds,'PixelSpacing',2)
    if np.min(px)<=0:raise ValueError('像素间距必须为正')
    ident=['StudyInstanceUID','SeriesInstanceUID','PatientID','FrameOfReferenceUID','Rows','Columns','Manufacturer','ManufacturerModelName','ConvolutionKernel','ReconstructionAlgorithm','SliceThickness','PixelPaddingValue','PixelPaddingRangeLimit']
    seen=set();pos=[];transforms=set()
    for h in headers:
        if h.get('Modality')!='CT' or 'LOCALIZER' in h.get('ImageType',[]):raise ValueError('仅支持单帧 CT 断层序列，请检查 NumberOfFrames (0028,0008) 和 ImageType')
        missing=[t for t in ('SeriesInstanceUID','StudyInstanceUID','Rows','Columns','SOPInstanceUID') if not h.get(t)]
        if missing:raise ValueError('缺失必要字段 '+', '.join(missing))
        if h.SOPInstanceUID in seen:raise ValueError('重复 SOP 实例，检查 SOPInstanceUID (0008,0018) 和重复拷贝')
        seen.add(h.SOPInstanceUID)
        for k in ident:
            if h.get(k)!=ds.get(k):raise ValueError('序列内字段不一致：'+k)
        if not np.allclose(vector(h,'PixelSpacing',2),px,atol=1e-5) or not np.allclose(vector(h,'ImageOrientationPatient',6),orient,atol=1e-5):
            raise ValueError('同一序列存在不同间距或方向')
        if str(h.get('RescaleType','') or '').upper().strip() not in ('','HU'):raise ValueError('非 HU 数据')
        slope=float(h.get('RescaleSlope',np.nan));offset=float(h.get('RescaleIntercept',np.nan))
        if slope<=0 or not np.isfinite([slope,offset]).all():raise ValueError('缺少有效 HU 变换，请检查 RescaleSlope 和 RescaleIntercept')
        transforms.add((slope,offset))
        pos.append(vector(h,'ImagePositionPatient',3))
    pos=np.array(pos)
    distance=pos@normal
    order=np.argsort(distance)
    step=np.diff(distance[order]);dz=float(np.median(step))
    def adjacent(j):
        a,b=(headers[order[k]].get('InstanceNumber','?') for k in (j,j+1))
        return f'实例 {a} 与 {b}，实测层距 {step[j]:.4f} mm'
    override=None
    if min(step)<.001 or np.max(abs(step-dz))>min(.05,dz*.05):
        duplicate=min(step)<.001
        j=int(np.argmin(step) if duplicate else np.argmax(abs(step-dz)))
        label='重复层位置' if duplicate else '层间距不均或疑似缺层'
        err=src.SpacingError(label+' · '+adjacent(j)+f'，中位层距 {dz:.4f} mm',headers,order,step,dz)
        if force is not True or duplicate:raise err
        override=dict(err.report,forced=True,originalSpan=float(step.sum()),workingSpan=dz*len(step),
            action=f'强制计算 · {len(err.pairs)} 处层距异常 · 仅按实有切片及中位层距 {dz:.4f} mm 排列，未补层。Z 坐标和定量为估算。')
    if np.max(np.linalg.norm(pos[order]-pos[order[0]]-np.outer(distance[order]-distance[order[0]],normal),axis=1))>.1:
        raise ValueError('切片中心存在横向漂移，请校正倾斜扫描')
    if len(transforms)!=1:raise ValueError('序列内 HU 变换不一致')
    slope,offset=transforms.pop()
    thickness=float(ds.SliceThickness) if ds.get('SliceThickness') is not None else None
    if thickness is not None and (not np.isfinite(thickness) or thickness<=0):raise ValueError('层厚不合法')
    warnings=[]
    if not ds.get('ConvolutionKernel'):warnings.append('缺少重建核，不能确认原始核一致')
    if not thickness:warnings.append('缺少标称层厚')
    elif thickness>1.5:warnings.append('厚层数据，重采样无法恢复细节')
    if thickness and dz>thickness+.05:warnings.append('层间距大于层厚，存在采样间隙')
    if not ds.get('RescaleType'):warnings.append('未声明 RescaleType，按 CT 变换核对 HU')
    if not ds.get('CTDIvol'):warnings.append('无 CTDIvol')
    if ds.get('ContrastBolusAgent'):warnings.append('存在对比剂标记，须单独分组')
    if min(ds.Rows,ds.Columns)<128 or dz*(len(headers)-1)<150:warnings.append('视野或扫描范围较小，请核实是否覆盖全肺')
    if ds.get('LossyImageCompression')=='01':warnings.append('有损压缩')
    kernel=str(ds.get('ConvolutionKernel','') or '').strip()
    qc=dict(version=VERSION,scanner=str(ds.get('Manufacturer',''))+' / '+str(ds.get('ManufacturerModelName','')),
            kernel=kernel,algorithm=str(ds.get('ReconstructionAlgorithm','') or ''),thickness=thickness,
            inputSize=[int(ds.Columns),int(ds.Rows),len(headers)],inputSpacing=[float(px[1]),float(px[0]),dz],
            maxStepDeviation=float(np.max(abs(step-dz))),slope=slope,intercept=offset,warnings=warnings)
    qc['spacingControl']=force is not True
    if override:
        qc['override']=override
        warnings.insert(0,override['action'])
    return order,qc

def read_series(folder,uid=None,stamp=None,force=False):
    from automatic import status
    from ct_routes import catalog
    if not uid:
        plans=catalog(folder,force=force)['plans']['single']
        if len({p['study'] for p in plans})!=1:
            raise ValueError('包含多名患者或多次检查，请打开单例或在 Atlas 指定序列')
        refs=sorted((p['first'] for p in plans),key=lambda x:-x['info']['count'])
        if len(refs)>1 and refs[1]['info']['count']>.9*refs[0]['info']['count']:
            raise ValueError('存在多套相近层数的轴位 CT，请在 Atlas 指定序列')
        uid=refs[0]['uid']
        stamp=refs[0]['info']['source']['stamp']
    groups,_,unread=src.scan(folder)
    if uid not in groups:raise ValueError('找不到所选序列，请重新导入')
    headers,source=src.prepare(groups[uid])
    if stamp and stamp!=source['stamp']:raise ValueError('导入后切片清单已改变，请重新导入并核对层距')
    files=[str(h.filename) for h in headers]
    del groups
    status('解码 CT 像素 · 交叉核对 HU')
    order,qc=inspect(headers,force)
    qc['source']=source
    if source['directories']>1 or source['copies']:qc['warnings'].append(src.summary(source))
    if unread:qc['warnings'].append(f'目录内另有 {unread} 个文件未读到有效 DICOM 文件头，请核对完整性')
    ds=headers[order[0]]
    from ct_routes import attach,record,SECONDARY_NOTE,image_rejection
    qc['series']=attach([headers[j] for j in order])
    route=record(ds)
    if route['derived']:raise ValueError(image_rejection(route))
    if qc['series']['secondaryAxial']:qc['warnings'].append(SECONDARY_NOTE)
    r=sitk.ImageSeriesReader();r.SetFileNames([files[j] for j in order]);r.SetOutputPixelType(sitk.sitkFloat32)
    img=r.Execute()
    if qc.get('override'):
        # Keep the original planes. The decoder's end-to-end average would inflate voxel volumes.
        img.SetSpacing((*img.GetSpacing()[:2],qc['inputSpacing'][2]))
    if list(img.GetSize())!=qc['inputSize'] or not np.allclose(img.GetSpacing(),qc['inputSpacing'],atol=.01):raise ValueError('解码后几何与 DICOM 不符')
    # DICOMOrient returns axial slices ordered in the positive LPS z direction.
    axial=order if img.GetDirection()[8]>0 else order[::-1]
    qc['instanceNumbers']=[str(headers[j].get('InstanceNumber','') or '') for j in axial]
    if qc['series']['contrastRisk'] and not ds.get('ContrastBolusAgent'):qc['warnings'].append('存在增强检查提示，须核实当前序列')
    hu=sitk.GetArrayViewFromImage(img)
    for j in [0,len(files)//2,len(files)-1]:
        raw=pydicom.dcmread(files[order[j]])
        try:expected=raw.pixel_array.astype('f')*qc['slope']+qc['intercept']
        except (RuntimeError,NotImplementedError):
            qc['warnings'].append('独立像素解码器不可用，未交叉核验 HU');break
        if not np.allclose(hu[j],expected,atol=.01):raise ValueError('HU 转换核验失败')
    if not np.isfinite(hu).all():raise ValueError('含非有限像素')
    qc['huRange']=[float(hu.min()),float(hu.max())]
    if qc['huRange'][0]>-500 or qc['huRange'][1]<-200:raise ValueError('CT 密度范围异常，请检查 HU 与图像类型')
    if ds.get('PixelPaddingValue') is not None:
        lo,hi=sorted([float(ds.PixelPaddingValue),float(ds.get('PixelPaddingRangeLimit',ds.PixelPaddingValue))])
        qc['paddingHU']=[x*qc['slope']+qc['intercept'] for x in (lo,hi)]
    return sitk.DICOMOrient(img,'LPS'),ds,qc

def grid(img,spacing,size):
    spacing=np.array(spacing,float);size=np.array(size,int)
    center=np.array(img.TransformContinuousIndexToPhysicalPoint((np.array(img.GetSize())-1)/2))
    half=abs(np.array(img.GetDirection()).reshape(3,3))@(np.array(img.GetSize())*img.GetSpacing()/2)
    if np.any(half*2>spacing*size+.001):raise ValueError('目标视野不足，已阻止裁剪。请改用宽视野或原始网格')
    origin=center-(size-1)*spacing/2
    # Retain aligned planes for equal spacing, including odd/even slice counts.
    if np.allclose(img.GetDirection(),np.eye(3).ravel(),atol=1e-5):
        same=np.isclose(img.GetSpacing(),spacing,atol=.00001)
        origin[same]=np.asarray(img.GetOrigin())[same]-np.floor((size-np.asarray(img.GetSize()))/2)[same]*spacing[same]
    return tuple(int(i) for i in size),tuple(origin),tuple(spacing),tuple(np.eye(3).ravel())

def sample(img,g,label=False):
    size,org,sp,dr=g
    return sitk.Resample(img,size,sitk.Transform(),sitk.sitkNearestNeighbor if label else sitk.sitkLinear,
                         org,sp,dr,0 if label else FILL,img.GetPixelID() if label else sitk.sitkFloat32)

def geometry(img,qc,profile):
    if profile not in ('native',*PROFILES):raise ValueError('未知预处理方案')
    if profile=='native':g=(img.GetSize(),img.GetOrigin(),img.GetSpacing(),img.GetDirection())
    else:g=grid(img,*PROFILES[profile])
    qc.update(profile=profile,outputSize=list(g[0]),outputSpacing=list(map(float,g[2])),outputOrigin=list(g[1]),outputDirection=list(g[3]))
    return g

def normalize(img,qc,profile):
    g=geometry(img,qc,profile)
    a=sitk.GetArrayFromImage(img).astype('f',copy=False)
    valid=np.ones_like(a,dtype='u1')
    if 'paddingHU' in qc:
        lo,hi=qc['paddingHU'];pad=(a>=lo)&(a<=hi)
        if pad.mean()>.6:raise ValueError('填充标记覆盖超过 60% 的体素，需复核')
        valid[pad]=0;a[pad]=FILL
    support=sitk.GetImageFromArray(valid);support.CopyInformation(img)
    sig=.5*np.sqrt(np.maximum(0,(np.array(g[2])/img.GetSpacing())**2-1))
    sig[sig<.01]=0
    qc.update(antiAliasSigmaPx=sig.tolist(),interpolation='native' if profile=='native' else 'linear',fillHU=FILL)
    if np.any(sig):ndi.gaussian_filter(a,sig[::-1],output=a,mode='nearest',truncate=3.)
    data=sitk.GetImageFromArray(a);data.CopyInformation(img)
    if profile!='native':
        data=sample(data,g);support=sample(support,g,True)
    qc['validFraction']=float(sitk.GetArrayViewFromImage(support).mean())
    return data,support

def label_on(mask,ref):
    return sitk.Resample(mask,ref,sitk.Transform(),sitk.sitkNearestNeighbor,0,mask.GetPixelID())

def bands(x):
    s=ndi.gaussian_filter(x,.8);t=ndi.gaussian_filter(x,1.6)
    return x-s,s-t

def energies(a):
    # Measure only internal air-bearing tissue on central slices, away from outside air.
    z=np.where(np.any(a>-250,axis=(1,2)))[0]
    vals=[]
    if len(z):
        for k in np.linspace(z[0]+.2*np.ptp(z),z[0]+.8*np.ptp(z),21).astype(int):
            x=a[k]
            body=ndi.binary_fill_holes(ndi.binary_closing(x>-400,iterations=3))
            m=ndi.binary_erosion(body&(x>-1010)&(x<-550),iterations=2)
            if m.sum()>=1000:vals.append([float(f[m].std()) for f in bands(x)])
    if len(vals)<5:raise ValueError('无法获得稳定的频带参考区')
    return np.median(vals,axis=0)

def kernel_policy(qc,policy,expected=''):
    if policy not in ('audit','strict','bands'):raise ValueError('未知核处理方式')
    qc['kernelPolicy']=policy
    if policy=='strict':
        tag=qc['scanner']+' / '+qc['kernel']
        if not qc['kernel'] or not expected.strip() or tag.casefold()!=expected.strip().casefold():
            raise ValueError('核匹配未通过。要求 厂商 / 机型 / 核名，实际 '+tag)
        qc['requiredKernel']=expected
    if policy=='bands':
        if qc['profile']!='standard':raise ValueError('实验性频带校正限定 1 mm 标准网格')
        qc['warnings'].append('研究性频带抑制，不等价于厂商重建核或真实层厚匹配')

def correct(img,support,qc,reference=None):
    if qc['kernelPolicy']!='bands':return img
    ref=reference or json.loads((BASE/'frequency_reference.json').read_text(encoding='utf8'))
    a=sitk.GetArrayFromImage(img)
    before=energies(a)
    gain=np.clip(np.array(ref['target'])/np.maximum(before,1e-6),.65,1.)
    ok=sitk.GetArrayViewFromImage(support)
    for z,x in enumerate(a):
        if not ok[z].any() or not np.any(gain<1):continue
        hi,mid=bands(x)
        x+=(gain[0]-1)*hi+(gain[1]-1)*mid
        x[ok[z]==0]=FILL
    qc.update(bandReference=ref,bandBefore=before.tolist(),bandGains=gain.tolist(),bandAfter=energies(a).tolist())
    out=sitk.GetImageFromArray(a);out.CopyInformation(img)
    return out
