"""Native grid CT segmentation and quantitative measurements."""
from pathlib import Path
import subprocess,sys,hashlib,json,os
import numpy as np, nibabel as nib
from scipy import ndimage as ndi

BASE=Path(__file__).resolve().parent
import threading
output_lock=threading.Lock()
def status(message):
    with output_lock:print('QCT '+message,file=sys.stderr,flush=True)

def heartbeat(stop):
    try:import psutil
    except ImportError:return
    root=psutil.Process()
    while not stop.wait(2):
        try:
            active=[root]+root.children(recursive=True)
            rss=cpu=0
            for proc in active:
                try:
                    t=proc.cpu_times()
                    rss+=proc.memory_info().rss
                    cpu+=t.user+t.system
                except psutil.Error:continue
            status(f'@活动进程 {len(active)}　·　内存 {rss/2**30:.2f} GB　·　当前进程 CPU 合计 {cpu:.1f} 秒')
        except psutil.Error:continue

def affine(img):
    f=np.eye(4)
    f[:3,:3]=np.reshape(img.GetDirection(),(3,3))@np.diag(img.GetSpacing())
    f[:3,3]=img.GetOrigin()
    return np.diag([-1,-1,1,1])@f

def read_mask(file,img):
    m=nib.load(file)
    if m.shape!=img.GetSize() or not np.allclose(m.affine,affine(img),rtol=0,atol=.001):
        raise ValueError('分割几何与 CT 不匹配 '+file.name)
    return np.ascontiguousarray(np.asanyarray(m.dataobj).T)

def model(img,vol,prepared=None,*,anatomy_only=False,fine=False):
    if fine and not anatomy_only:raise ValueError('精细模型仅用于肺叶推理')
    name='fine291' if fine else 'anatomy'
    f=affine(img)
    if prepared is None:
        h=hashlib.sha256(f.tobytes())
        choice=os.environ.get('LUNG_DEVICE','auto')
        if choice=='cpu':h.update(b'cpu')
        if (BASE/'offline.json').exists():h.update(b'lungstation-1.4-cu128')
        h.update(np.ascontiguousarray(vol))
        work=Path(os.environ.get('LUNG_CACHE',BASE/'cache'))/'qct'/h.hexdigest()
        work.mkdir(parents=True,exist_ok=True)
        if (not anatomy_only and not (work/'tree.nii.gz').exists()) or not (work/(name+'.nii.gz')).exists():
            status('生成 CT 输入 · 检测本地计算设备')
            if not (work/'image.nii.gz').exists():
                nib.save(nib.Nifti1Image(vol.T,f),work/'image.tmp.nii.gz')
                (work/'image.tmp.nii.gz').replace(work/'image.nii.gz')
            logpath=work/('fine291.log' if fine else 'inference.log')
            cfg=json.loads((BASE/'models.json').read_text(encoding='utf8'))
            with open(logpath,'w',encoding='utf8') as log:
                proc=subprocess.Popen([str((BASE/cfg['python']).resolve()),'-B','-X','utf8','-u',str(BASE/'segment.py'),str(work)]+(['--anatomy-only'] if anatomy_only else [])+(['--fine'] if fine else []),cwd=BASE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdout=subprocess.PIPE,stderr=log,encoding='utf8',errors='replace')
                for line in proc.stdout:
                    log.write(line)
                    if line.startswith('RUNTIME '):
                        report=json.loads(line[8:])
                        status('PyTorch '+report['torch']+' · '+(report.get('name') or report['reason']))
                    if line.startswith('DEVICE '):status('GPU 不可用，切换至 CPU' if 'fallback' in line else '计算设备 · '+line.split()[1].upper())
                    if ' start ' in line:
                        title=line.split()[-1].upper()+' · '+('分割气道、管壁与动静脉' if 'lung_vessels' in line else '1.5 mm 精细 · 分割五肺叶' if fine else '3 mm 快速 · 分割五肺叶、胸椎与肌肉')
                        status(title)
                    if line.startswith('TILES '):
                        _,done,total=line.split()
                        status(f'{title} |{done}/{total} 分块')
                        if done==total:status(title+' · 整理分块预测')
                if proc.wait():raise RuntimeError(('1.5 mm 精细分割失败，请核对 Dataset291 权重或改用 3 mm。日志 ' if fine else '自动分割失败，请检查 ')+str(logpath))
    else:work=Path(prepared)
    status('读取分割结果 · 校验空间位置和类别')
    anatomy=read_mask(work/(name+'.nii.gz'),img)
    if anatomy_only:
        if not np.isin(anatomy,[10,11,12,13,14]).any():raise ValueError('标准网格分割无肺区')
        return anatomy
    tree=read_mask(work/'tree.nii.gz',img)
    if not np.isin(anatomy,[10,11,12,13,14]).any() or tree.max()!=4:raise ValueError('模型未识别到完整肺部结构')
    return anatomy,tree

def density(x,clusters):
    sizes,c=np.unique(clusters[clusters>=3],return_counts=True)
    d={'HAA':100*np.mean((x>=-600)&(x<=-250))}
    if len(sizes)>=4:
        d['Dvalue']=-np.polyfit(np.log(sizes),np.log(np.cumsum(c[::-1])[::-1]),1)[0]
    return d

def parenchyma(a,labels,sp,d,sl):
    # Central vs peripheral by axial distance to lung boundary.
    totals=np.zeros(4,dtype=np.int64)
    for z in range(sl.start,sl.stop):
        m=labels[z]>0
        if not m.any():continue
        inside=ndi.distance_transform_edt(m,sampling=sp[1:])>=20
        rim=m & ~inside
        low=a[z]<-950
        totals+=[inside.sum(),(inside&low).sum(),rim.sum(),(rim&low).sum()]
    n,c,r,p=totals
    if n and r and p:d['CPRatio']=(c/n)/(p/r)

def body(a,atlas,sp,d,ds):
    dz,dy,dx=sp
    # T12 midpoint of vertebral coverage.
    levels=np.where((atlas==32).any(axis=(1,2)))[0]
    if len(levels):
        z=int(np.median(levels))
        esm=np.isin(atlas[z],[86,87])
        if esm.any():
            d['ESMCSA']=esm.sum()*dy*dx/100
            d['ESMlevel']=z+1
            d['ESMhu']=a[z][esm].mean()
            d['MFF']=100*np.mean((a[z][esm]>=-190)&(a[z][esm]<=-30))
            d['IMAT']=d['ESMCSA']*d['MFF']/100
    if ds.get('PatientSize') and .5<float(ds.PatientSize)<2.5:
        d['Height']=float(ds.PatientSize)*100
        if d.get('ESMCSA'):d['ESMI']=d['ESMCSA']/float(ds.PatientSize)**2
    # Sample noise only in uniform external air away from image edges/padding.
    patches=[]
    for z in np.linspace(0,len(a)-1,15).astype(int):
        for x in (a.shape[2]//3,2*a.shape[2]//3):
            for y in (25,45,65):
                roi=a[z,y:y+16,x:x+16]
                if roi.size==256 and -1030<roi.mean()<-950 and np.ptp(roi)>5 and roi.max()<-800:
                    patches.append(roi.std(ddof=1))
    if patches:d['Noise']=np.median(patches)

def analyze(a,labels,anatomy,tree,spacing,d,sl,ds):
    from trees import airway,vascular
    sp=np.array(spacing[::-1])
    status('分析肺实质空间分布与胸部组织')
    parenchyma(a,labels,sp,d,sl)
    if sl.start==0 and sl.stop==len(a):body(a,anatomy,sp,d,ds)
    t=tree[sl]
    v=np.prod(sp)/1000
    d.update(LumenML=(t==1).sum()*v,WallML=(t==2).sum()*v)
    status('提取气道中心线与正交截面')
    rows=airway(t,sp,d,sl.start)
    status('计算动静脉骨架与血管容积分箱')
    vascular(t,labels[sl]>0,sp,d)
    return rows
