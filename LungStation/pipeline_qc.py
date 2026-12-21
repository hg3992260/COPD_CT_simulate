"""Connect headless CT preflight to analysis without changing the native archive."""
import numpy as np
import SimpleITK as sitk
import preprocess as pp

def plan(p,phases):
    profile=p.get('profile','standard')
    mode=p.get('mode','compare') if profile!='native' else 'native'
    if p.get('mode')=='mapped' and (profile!='standard' or 'exp' in phases or not p.get('auto',True) or p.get('policy')=='bands'):
        raise ValueError('肺叶回映限单期自动分割、1 mm 标准网格与原始重建核')
    if mode not in ['native','compare','normalized','mapped']:raise ValueError('无效分析模式')
    if mode=='native' and profile!='native':raise ValueError('原始网格参数冲突')
    if mode=='normalized' and not p.get('auto',True):raise ValueError('外部掩膜采用原始网格，请选择原始主分析＋对照')
    for name,(im,ds,q) in phases.items():
        pp.geometry(im,q,profile)
        pp.kernel_policy(q,p.get('policy','audit'),p.get('expected',''))
        q['mode']=mode
        if mode=='normalized':q['warnings'].append('全流程使用重采样数据，密度阈值及小结构测量可能改变')
    if 'exp' in phases:
        iq,eq=[phases[k][2] for k in ('insp','exp')]
        if not iq['kernel'] or not eq['kernel'] or any(iq[k]!=eq[k] for k in ('kernel','scanner','algorithm')):
            if p.get('policy')=='strict':raise ValueError('呼吸相重建协议不同')
            iq['warnings'].append('双期重建协议不一致或未知，不能确认可比性')
        if iq['thickness']!=eq['thickness']:iq['warnings'].append('双相标称层厚不同')
    return mode

def prepare(im,q):
    target,support=pp.normalize(im,q,q['profile'])
    target=pp.correct(target,support,q)
    if q['mode']=='normalized':
        native,ok=pp.normalize(im,dict(q),'native') if 'paddingHU' in q else (im,None)
        return target,support,native,ok
    if q['mode']=='native':
        return target,support,None,None
    native,ok=pp.normalize(im,dict(q),'native')
    return native,ok,target,support

def section(p,native,analysis):
    n=native.GetSize()[2]
    a=int(p.get('start') or 1)-1;b=int(p.get('end') or n)
    if p.get('center'):
        z=int(p['center'])-1
        mm=float(p.get('radius') or 100)
        if not 0<=z<n or not np.isfinite(mm) or mm<0:raise ValueError('中心层或半径超出范围')
        radius=int(mm/native.GetSpacing()[2]+1e-6)
        a,b=max(0,z-radius),min(n,z+radius+1)
    if not 0<=a<b<=n:raise ValueError('层段超出范围')
    if a==0 and b==n:return 0,analysis.GetSize()[2]
    if native.IsSameImageGeometryAs(analysis):return a,b
    if not np.allclose(native.GetDirection(),np.eye(3).ravel(),atol=.001):
        raise ValueError('斜轴位层段请使用原始网格主分析')
    z0=native.GetOrigin()[2];dz=native.GetSpacing()[2]
    z=analysis.GetOrigin()[2]+np.arange(analysis.GetSize()[2])*analysis.GetSpacing()[2]
    ids=np.flatnonzero((z>=z0+(a-.5)*dz)&(z<z0+(b-.5)*dz))
    if not ids.size:raise ValueError('选中范围内没有目标层中心，请扩大范围')
    return int(ids[0]),int(ids[-1]+1)

def compare(img,other,support,labels,sl,q,regions,results):
    if other is None:return
    m=np.zeros_like(labels);m[sl]=labels[sl]
    lab=sitk.GetImageFromArray(m);lab.CopyInformation(img)
    x=sitk.GetArrayFromImage(pp.label_on(lab,other))
    if support is not None:x[sitk.GetArrayViewFromImage(support)==0]=0
    ct=sitk.GetArrayViewFromImage(other)
    rows={}
    for j,r in enumerate(regions):
        if r not in results:continue
        zone=x>0 if j==0 else (x>0)&(x<=2) if j==1 else x>2 if j==2 else x==j-2
        hu=ct[zone]
        if not len(hu):continue
        secondary=dict(TLV=len(hu)*np.prod(other.GetSpacing())/1000,LAA=100*(hu<-950).mean(),
                       PD15=np.percentile(hu,15),MLD=hu.mean(dtype=float))
        primary={k:results[r][k] for k in secondary}
        native,norm=(secondary,primary) if q['mode']=='normalized' else (primary,secondary)
        rows[r]=dict(native=native,processed=norm,deltaLAA=norm['LAA']-native['LAA'])
    q['comparison']=rows
    if 'whole_lung' in rows and abs(rows['whole_lung']['deltaLAA'])>1:
        q['warnings'].append('标准化与原始 LAA 差值超过 1 个百分点，勿混用')
