"""Local research measurements. All arrays use z,y,x; lung labels follow TotalSegmentator names."""
from pathlib import Path
import automatic as auto
import preprocess as pp
import pipeline_qc as pipe
import density_protocol as density
from lobe_refine import refine
from boundary_analysis import compare_labels
from contour_edits import revise
import sys,json,csv,base64,io,os
import numpy as np,SimpleITK as sitk,pydicom
from scipy import ndimage as ndi
from PIL import Image
from registration import register_images,compute_volume_change_map

root=Path(__file__).resolve().parent.parent/'JNDX'/'_量化测试结果'
regions=['whole_lung','left_lung','right_lung','left_upper_lobe','left_lower_lobe','right_upper_lobe','right_middle_lobe','right_lower_lobe']
def series(folder,uid=None):
    return pp.read_series(folder,uid)[:2]

import ct_routes as ct
from ct_routes import check_pair

def rough(a):
    out=np.zeros_like(a,dtype=bool)
    for z,s in enumerate(a):
        body=ndi.binary_fill_holes(ndi.binary_closing(s>-400,iterations=3))
        lab,n=ndi.label(body & (s<-400) & (s>=-1024))
        sizes=np.bincount(lab.ravel())
        for k in np.argsort(sizes[1:])[-2:]+1:
            if sizes[k]>s.size*.005:out[z]|=ndi.binary_fill_holes(lab==k)
    return out

def mask(file,img):
    m=sitk.DICOMOrient(sitk.ReadImage(str(file)),'LPS')
    if not img.IsSameImageGeometryAs(m,1e-3,1e-5):raise ValueError('掩膜几何与 CT 不匹配 '+file.name)
    return sitk.GetArrayFromImage(m)>0

def prm(a,b):
    return 1+(a<-950).astype('u1')*3+(b<-856).astype('i1')*np.where(a<-950,-1,1)

def stats(a,m,v):
    x=a[m]
    if not x.size:return {}
    l,n=ndi.label(m & (a<-950))
    sizes=np.bincount(l.ravel())[1:]
    hist=np.histogram(x,bins=128,range=(-1024,1024))[0]
    h=hist[hist>0]/max(1,hist.sum())
    return dict(**auto.density(x,sizes),Texture=-np.sum(h*np.log2(h)),ClusterMedian=v*np.median(sizes) if n else 0,TLV=v*x.size,LAAvol=v*(x<-950).sum(),LAA=100*(x<-950).mean(),MLD=x.mean(),
        PD15=np.percentile(x,15),Clusters=n,MaxCluster=v*sizes.max(initial=0))

def lobe_plan(p):
    if not p.get('auto',True):return None
    mode=p.get('lobeMode','fast')
    primary=p.get('lobePrimary','fast') if mode=='dual' else mode
    if mode not in ('fast','fine','dual') or primary not in ('fast','fine'):
        raise ValueError('请选择有效的肺叶分割模式和主定量模型')
    names={'fast':'3 mm','fine':'1.5 mm'}
    other='fine' if primary=='fast' else 'fast'
    return dict(mode=mode,primary=primary,label=names[primary],
        reference=other if mode=='dual' else None,referenceLabel=names[other] if mode=='dual' else None,
        model=291 if primary=='fine' else 297)

def run(p,prepared=None,*,model_loader=None):
    if p.get('previewGap'):
        from source_qc import preview
        return preview(p['insp'],p['uid'],p['stamp'],p['index'])
    if p.get('discover'):
        auto.status('正在识别检查、期相与重建类型')
        return ct.catalog(p['insp'],p.get('uid'),p.get('forceSpacing') is True)
    workflow=p.get('workflow') or ('respiratory' if p.get('exp') else 'single')
    if workflow not in ct.MODES or bool(p.get('exp'))!=(workflow=='respiratory') or bool(p.get('other'))!=(workflow in ('spectral','contrast')):
        raise ValueError('输入序列与所选模式不匹配，禁止混用呼吸和对照序列')
    auto.status('逐层核验 DICOM · 层位置 / 方向 / HU / 重建核')
    force=p.get('forceSpacing') is True and workflow=='single'
    primary=pp.read_series(p['insp'],p.get('uid'),p.get('stamp'),force)
    if primary[2].get('override'):
        auto.status(primary[2]['override']['action'])
    phases={'insp':primary}
    paired=None
    if workflow=='respiratory':
        phases['exp']=pp.read_series(p['exp'],p.get('expUid'),p.get('expStamp'))
        check_pair(primary[1],phases['exp'][1])
    if workflow in ('spectral','contrast'):
        paired=pp.read_series(p['other'],p.get('otherUid'),p.get('otherStamp'))
        ct.validate(ct.record(primary[1]),ct.record(paired[1]),workflow)
        if not p.get('auto',True):raise ValueError('对照分析需开启自动分割')
        if workflow=='spectral':
            if not primary[0].IsSameImageGeometryAs(paired[0],1e-4,1e-6):raise ValueError('能谱序列空间位置不一致，禁止共用掩膜')
            if p.get('mode')=='normalized' or p.get('policy')=='bands':raise ValueError('能谱固定掩膜对照仅支持原始 HU')
        if workflow=='contrast' and any(p.get(k) for k in ('start','end','center','radius')):
            raise ValueError('增强期独立分割仅支持全肺，请清空层段')
        pipe.plan(p,{'insp':paired})
    pipe.plan(p,phases)
    for _,_,quality in phases.values():quality['lobeModel']=lobe_plan(p)
    pipe.section(p,primary[0],primary[0])
    if p.get('preflightOnly'):
        result=dict(qc={k:x[2] for k,x in phases.items()},note='质控完成 · 未启动分割')
    else:
        result=_measure(p,phases,prepared,model_loader,paired if workflow=='spectral' else None)
        if workflow=='contrast':
            auto.status('独立分割增强对照期 · 不执行呼吸配准')
            other=_measure(p,{'insp':paired},None,model_loader,None,secondary=True)
            result['comparisonData']=other['data']
            result['comparisonBranches']=other['branches']
            if result.get('modelBoundary') and other.get('modelBoundary'):
                result['modelBoundary']['otherData']=other['modelBoundary']['data']
            if result.get('boundary') and other.get('boundary'):
                result['boundary']['otherData']=other['boundary']['data']
    if paired:
        result['qc']['other']=paired[2]
        if workflow=='contrast':primary[2]['warnings'].append('增强期独立分割，差值为区域汇总差，未进行体素配准')
        else:primary[2]['warnings'].append('同空间固定肺掩膜对照，仅比较原始 HU 密度')
    result['workflow']=workflow
    result['note']=('强制计算 · 层距异常 · 估算值 · ' if primary[2].get('override') else '')+ct.MODES[workflow]+' · '+result['note']
    return result

def _measure(p,phases,prepared,model_loader,spectral,secondary=False):
    native,i,q=phases['insp']
    mode=q['mode']
    qc={k:x[2] for k,x in phases.items()}
    if prepared and mode=='normalized':raise ValueError('原始缓存不能用于重采样网格')
    auto.status('物理坐标重采样 · 有效视野与频带检查')
    img,support,other,otherOK=pipe.prepare(native,q)
    start,end=pipe.section(p,native,img)
    q['analysisSlices']=[start+1,end]
    if p.get('exp'):
        moving,expSupport=pipe.prepare(phases['exp'][0],qc['exp'])[:2]
    auto.status('按所选分析网格计算')
    a=sitk.GetArrayFromImage(img).astype('f')
    sp=img.GetSpacing()
    v=np.prod(sp)/1000
    labels=np.zeros(a.shape,'u1')
    display=None
    automated=p.get('auto',True)
    editor=None
    spec=lobe_plan(p)
    reference=None
    if p.get('correction') is not None and not automated:raise ValueError('仅自动分割结果支持肺叶轮廓修订')
    if automated:
        anatomy,tree,*override=(model_loader or auto.model)(img,a,prepared)
        native_labels=override[0] if override else density.lung_labels(anatomy)
        if override and spec['mode']!='fast':raise ValueError('外部标签不支持自动模型对照')
        def predict_lobes(which):
            fine=which=='fine'
            auto.status(('1.5 mm 精细' if fine else '3 mm 快速')+' · 核对肺叶分割')
            if mode!='mapped' and not fine:return native_labels,None
            target=other if mode=='mapped' else img
            atlas=(model_loader or auto.model)(target,sitk.GetArrayViewFromImage(target),anatomy_only=True,**({'fine':True} if fine else {}))
            mask=density.transfer(img,other,atlas,otherOK,support) if mode=='mapped' else density.lung_labels(atlas)
            return mask,atlas
        if spec['reference']:
            reference,_ref=predict_lobes(spec['reference'])
            del _ref
            reference[sitk.GetArrayViewFromImage(support)==0]=0
        labels,atlas=predict_lobes(spec['primary'])
        if mode=='mapped':
            auto.status('标准网格分割肺叶 · 回映原始 HU')
            native_labels[sitk.GetArrayViewFromImage(support)==0]=0
            mapped=labels
            if p.get('refineLobes',True):
                display=refine(a,mapped,img,support,q,other,atlas,otherOK,auto.status)
            q['labelAudit']=density.audit(a,native_labels,mapped,sp)
            labels=mapped
            del atlas
        elif p.get('refineLobes',True) and not override:
            display=refine(a,labels,img,support,q,status=auto.status)
        del native_labels
    elif p.get('masks'):
        for j,name in enumerate(regions[3:],1):
            side,pos,_=name.split('_')
            one=mask(Path(p['masks'])/f'lung_{pos}_lobe_{side}.nii.gz',img)
            if (labels[one]>0).any():raise ValueError('肺叶掩膜重叠')
            labels[one]=j
    else:labels[rough(a)]=1
    labels[sitk.GetArrayViewFromImage(support)==0]=0
    if automated and not secondary:
        if p.get('correction') is not None:auto.status('校验手工轮廓 · 重算定量和图层')
        labels,display,editor=revise(img,i,a,labels,display,support,q,p.get('correction'),start,end)
    if automated:
        tree[~sitk.GetArrayViewFromImage(support).astype(bool)]=0
        anatomy[sitk.GetArrayViewFromImage(support)==0]=0
    lung=labels>0
    if not lung.any():raise ValueError('没有有效肺区，请核对分割')
    sl=slice(start,end)
    maps={'LAA':(a<-950)&lung}
    if p.get('exp'):
        m=sitk.GetImageFromArray(lung.astype('u1'));m.CopyInformation(img)
        level=int(p.get('meshLevel',0))
        mesh=(8,8,4)
        if level:
            if not 1<=level<=5:raise ValueError('配准网格级别无效')
            xy,zmm=[(80,120),(50,75),(35,55),(24,36),(18,27)][level-1]
            mesh=tuple(max(2,int(np.ceil(n*s/t))) for n,s,t in zip(img.GetSize(),sp,(xy,xy,zmm)))
        q['mesh']=list(mesh)
        auto.status('双相配准 · 估计呼吸形变与体积变化')
        tx=register_images(img,moving,mesh_size=mesh,fixed_mask=m)
        b=sitk.GetArrayFromImage(sitk.Resample(moving,img,tx,sitk.sitkLinear,-4096,sitk.sitkFloat32))
        jac=sitk.GetArrayFromImage(compute_volume_change_map(img,tx))
        ex=sitk.GetArrayFromImage(moving)
        if automated:
            if spec['primary']=='fine':exp_anatomy=(model_loader or auto.model)(moving,ex,anatomy_only=True,fine=True)
            else:exp_anatomy,_=(model_loader or auto.model)(moving,ex)
            el=density.lung_labels(exp_anatomy)
            em=el>0
            del el,exp_anatomy
        else:em=rough(ex)
        em &= sitk.GetArrayViewFromImage(expSupport)>0
        mm=sitk.GetImageFromArray(em.astype('u1'));mm.CopyInformation(moving)
        valid=lung & (jac>0) & (sitk.GetArrayFromImage(sitk.Resample(mm,img,tx,sitk.sitkNearestNeighbor))>0)
        maps.update(PRM=np.where(valid,prm(a,b),0).astype('u1'),V=np.where(valid,jac,0))
        if valid[sl].any():
            vc=jac[sl][valid[sl]]
            active=valid[sl]
            q['volumeChange']=dict(mismatchML=v*np.count_nonzero(active&(a[sl]>-950)&(b[sl]<-856)),
                trappedML=v*np.count_nonzero(active&(b[sl]>=-950)&(b[sl]<=-856)),p5=np.percentile(vc,5),p95=np.percentile(vc,95),
                below95=100*np.mean(vc<95),above105=100*np.mean(vc>105))
    def quantify(labels):
        lung=labels>0
        out={}
        auto.status('统计全肺、左右肺和肺叶参数')
        for j,name in enumerate(regions if automated or p.get('masks') else regions[:1]):
            l=labels[sl]
            r=[l>0,(l>0)&(l<=2),l>2][j] if j<3 else l==j-2
            d=stats(a[sl],r,v)
            if not d:continue
            out[name]=d
            if 'PRM' in maps:
                ok=r & valid[sl]
                d.update(Coverage=100*ok.sum()/r.sum(),Folds=100*(jac[sl][r]<=0).mean())
                if ok.any():
                    x=maps['PRM'][sl][ok]
                    for idx,key in enumerate(['Normal','fSAD','Emph','EE'],1):
                        d[key]=100*(x==idx).mean();d[key+'Vol']=v*(x==idx).sum()
                    d.update(V=jac[sl][ok].mean(),Vsd=jac[sl][ok].std(),Jac=jac[sl][ok].mean()/100,Trap=100*(b[sl][ok]<-856).mean(),ExpMLD=b[sl][ok].mean())
                    if a[sl][ok].mean():d['EI']=d['ExpMLD']/a[sl][ok].mean()
        if not out:raise ValueError('所选范围无肺组织')
        d=out[regions[0]]
        d['Spacing']=sp[2]
        for key in ('CTDIvol','SliceThickness'):
            if i.get(key) is not None:d[key]=float(i.get(key))
        if 'PRM' in maps and not start and end==len(a):
            d['ExpTLV']=np.prod(moving.GetSpacing())*em.sum()/1000
        if len(out)==8:
            if all('fSAD' in out[k] for k in regions[3:]):d['PRMHetero']=np.std([out[k]['fSAD'] for k in regions[3:]])
            upper=sum(out[k]['LAAvol'] for k in regions if 'upper' in k)/sum(out[k]['TLV'] for k in regions if 'upper' in k)
            lower=sum(out[k]['LAAvol'] for k in regions if 'lower' in k)/sum(out[k]['TLV'] for k in regions if 'lower' in k)
            if lower:d['ULratio']=upper/lower
            x=[out[k]['LAA'] for k in regions[3:]]
            d.update(Hetero=np.std(x),UpperLower=np.mean([x[0],x[2]])-np.mean([x[1],x[4]]))
        if not automated and p.get('vessel'):
            from vessels import csa_stats
            vm=mask(Path(p['vessel']),img)[sl]&lung[sl]
            if not vm.any():raise ValueError('血管掩膜为空')
            t,_,_=csa_stats(vm,sp[::-1])
            d.update(BV1=t['BV1'],BV5=t['BV5cum'],BV510=t['BV5_10'],BV1015=t['BV10_15'],TBV=t['TBV'])
        branches=[]
        if automated:
            branches=auto.analyze(a,labels,anatomy,tree,sp,d,sl,i)
        elif p.get('airways'):
            from airway import sections
            folder=Path(p['airways'])
            branches=sections(mask(folder/'lung_airways.nii.gz',img)[sl],mask(folder/'lung_airways_wall.nii.gz',img)[sl],sp,start,d)
        alternate={}
        if spectral:
            auto.status('固定肺掩膜 · 分区复算能谱对照')
            alt,ok=pp.normalize(spectral[0],dict(spectral[2]),'native')
            if np.any(lung[sl] & (sitk.GetArrayViewFromImage(ok)[sl]==0)):
                raise ValueError('能谱对照图像的填充区覆盖肺组织')
            second=sitk.GetArrayViewFromImage(alt)[sl]
            l=labels[sl]
            for j,name in enumerate(regions):
                if name not in out:continue
                r=[l>0,(l>0)&(l<=2),l>2][j] if j<3 else l==j-2
                x=second[r]
                alternate[name]=dict(TLV=len(x)*v,LAAvol=(x<-950).sum()*v,LAA=100*(x<-950).mean(),
                    MLD=x.mean(dtype=float),PD15=np.percentile(x,15))
        return out,branches,alternate

    out,branches,alternate=quantify(labels)
    pipe.compare(img,other,otherOK,labels,sl,q,regions,out)
    boundary=modelBoundary=None
    if automated:
        q['quantificationMask']='manual' if q.get('manualContour') else 'original'
        maps['Tree']=tree
        maps['Lobes']=labels
        if display is not None:
            auto.status('复核平滑边界 · 固定 CT、模型及配准结果')
            instances=q.get('instanceNumbers') if mode!='normalized' else None
            boundary=compare_labels(img,a,labels,display,sl,instances)
            # Registration and the moving mask stay fixed for respiratory comparisons.
            changed,_,changed_alt=quantify(display)
            boundary['data']=changed
            if changed_alt:boundary['otherData']=changed_alt
            if abs(boundary['deltaPP'])>.1 and not any('边界调整' in t for t in q['warnings']):
                q['warnings'].append('分析范围内平滑边界与定量分割的 LAA 差异超过 0.1 个百分点，请复核')
            maps['RawLobes']=labels
            maps['Lobes']=display
        if reference is not None:
            auto.status('双模型对照 · 同一 CT 网格复算参照参数')
            instances=q.get('instanceNumbers') if mode!='normalized' else None
            modelBoundary=compare_labels(img,a,labels,reference,sl,instances)
            modelBoundary['data'],_,reference_other=quantify(reference)
            if reference_other:modelBoundary['otherData']=reference_other
            modelBoundary['model']=spec
            n,_,m,_,add,_,drop,_,_=modelBoundary['counts']
            modelBoundary['dice']=1-(add+drop)/(n+m)
            maps['ReferenceLobes']=reference
            q['modelComparison']=dict(dice=modelBoundary['dice'],deltaPP=modelBoundary['deltaPP'],deltaML=modelBoundary['deltaML'])
            if abs(modelBoundary['deltaPP'])>.1:q['warnings'].append('双模型 LAA 差异超过 0.1 个百分点，请复核分歧层面')
    if secondary:return dict(data=out,branches=branches,boundary=boundary,modelBoundary=modelBoundary)
    pics={}
    z=start+int(np.argmax(lung[sl].sum((1,2))))
    for key,ma in maps.items():
        pics[key]=[]
        for axis,at in enumerate([z,a.shape[1]//2,a.shape[2]//2]):
            gray=np.clip((a.take(at,axis)+1350)*.17,0,255)
            rgb=np.repeat(gray[:,:,None],3,2)
            t=ma.take(at,axis)
            colors=np.array([[0,0,0],[49,202,142],[255,193,43],[255,68,55],[60,142,243],[174,107,233]])
            idx=np.where(t<80,3,np.where(t>120,4,1)) if key=='V' else t.astype(int) if key in ('PRM','Lobes','RawLobes','ReferenceLobes','Tree') else t.astype(int)*3
            rgb[t>0]=.4*rgb[t>0]+.6*colors[idx[t>0]]
            im=Image.fromarray(rgb.astype('u1'))
            if axis:im=im.transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize((im.width,max(1,round(im.height*sp[2]/sp[axis-1]))))
            f=io.BytesIO();im.save(f,'PNG');pics[key].append(base64.b64encode(f.getvalue()).decode())
    stack=None
    if os.environ.get('LUNG_VIEW'):
        import slice_cache
        auto.status('生成三视图与逐层浏览缓存')
        stack=slice_cache.save(os.environ['LUNG_VIEW'],a,maps,sp,z)
    return dict(qc=qc,data=out,editor=editor,boundary=boundary,modelBoundary=modelBoundary,comparisonData=alternate,pics=pics,stack=stack,branches=branches,note=((('双模型 · 主定量 ' if spec['reference'] else '肺叶 ')+spec['label']+' · ') if spec else '')+('手工修订定量 · ' if q.get('manualContour') else '原始分割定量 · ' if automated else '')+('标准网格主分析' if mode=='normalized' else '标准肺叶回映 · 原始 HU 与原始气道血管' if mode=='mapped' else '原始主分析')+' · '+q['profile']+' / '+q['kernelPolicy']+' · '+('自动分割 · 正交估算 · ' if automated else '轴向气道估算 · ' if branches else '')+f'{start+1}–{end} / {len(a)} 层 · Δz {sp[2]:.3f} mm · '+('五叶掩膜' if automated or p.get('masks') else '自动粗分割，需核对')+(' · 需核对双相配准' if p.get('exp') else ''))

RESULTS=Path(os.environ.get('LUNG_RESULTS',auto.BASE/'results'))
def sample(case,variant='native'):
    if case not in ['CASE_%02d'%j for j in range(1,7)]:raise ValueError('未知病例')
    if variant in ('normalized','mapped'):
        path=RESULTS/'grid_study'/case
        if variant=='mapped':path=path/'mapped'
        return json.loads((path/'result.json').read_text(encoding='utf8'))
    if variant!='native':raise ValueError('未知处理方案')
    actual=RESULTS/'JNDX'/case/'result.json'
    if actual.exists():
        result=json.loads(actual.read_text(encoding='utf8'))
        report=RESULTS/'preflight'/(case+'.json')
        if report.exists():
            q=json.loads(report.read_text(encoding='utf8'))
            q.update(mode='compare',comparison={'whole_lung':dict(native=q['native'],processed=q['standard'],deltaLAA=q['standard']['LAA']-q['native']['LAA'])})
            q['kernelPolicy']='audit'
            if abs(q['comparison']['whole_lung']['deltaLAA'])>1:q['warnings'].append('标准化与原始 LAA 差值超过 1 个百分点，勿混用')
            result['qc']={'insp':q}
        return result
    def rows(file):
        with open(root/file,encoding='utf-8-sig') as f:return [x for x in csv.DictReader(f) if x['case_id']==case]
    out={r['region']:dict(TLV=float(r['lung_ml']),LAAvol=float(r['laa950_ml']),LAA=float(r['laa950_pct'])) for r in rows('cohort_lobe_metrics_long.csv')}
    d=out['whole_lung']
    b=rows('airway_branch_metrics/airway_branch_metrics.csv')
    for k,col in zip(['LA','LD','WA','WApc'],['lumen_area_mm2_median','equivalent_diameter_mm_median','wall_area_mm2_median','wa_pct_median']):
        d[k]=np.median([float(r[col]) for r in b if r[col]])
    r=rows('airway_branch_metrics/airway_pi10_summary.csv')[0]
    for k,col in zip(['Pi10','Slope','Intercept','R2','Nfit','Nbranch'],['pi10_mm','pi10_slope','pi10_intercept','pi10_r2','fit_branches','valid_branches']):
        if r[col]:d[k]=float(r[col])
    return dict(archive=True,data=out,branches=b,note=case+' · JNDX 存档 · 单期 · 分支中位数及拟合未验证')
if __name__=='__main__':
    p=json.load(sys.stdin)
    p.setdefault('auto',True)
    import threading
    stop=threading.Event()
    worker=threading.Thread(target=auto.heartbeat,args=(stop,),daemon=True)
    worker.start()
    try:result=sample(p['case'],p.get('variant','native')) if p.get('case') else run(p)
    except ct.CatalogError as exc:
        result=dict(importError=str(exc),diagnostics=getattr(exc,'diagnostics',None))
    finally:
        stop.set()
        worker.join(timeout=1)
    print(json.dumps(result,default=float,allow_nan=False))
