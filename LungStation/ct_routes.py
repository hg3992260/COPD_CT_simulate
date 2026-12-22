"""Route single-frame CT by series evidence. Recheck all slices on every calculation."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import itertools, re, os
import pydicom

MODES={'single':'单期肺 CT','respiratory':'吸呼双期','spectral':'能谱对照','contrast':'增强多期'}
PHASE={'arterial':'动脉期','venous':'静脉期','delayed':'延迟期','enhanced':'增强未分期',
       'insp':'吸气','exp':'呼气','unknown':'期相未标','plain':'平扫','conflict':'标记冲突'}
RECON={'mixed':'混合能','high':'高能','low':'低能','lung':'肺核','soft':'软组织核','other':'常规重建','spectral':'能谱未分型'}
ROLES={'arterial':r'动脉|(?<![A-Z])(?:ARTERIAL|ART|AORTIC|CTA|CTPA|AP)(?![A-Z])',
       'venous':r'静脉|门脉|(?<![A-Z])(?:VENOUS|VEN|PORTAL|VP|PVP|CTV)(?![A-Z])',
       'delayed':r'延迟|平衡期|(?<![A-Z])(?:DELAY(?:ED)?|EQUILIBRIUM)(?![A-Z])',
       'insp':r'吸气|吸氣|(?<![A-Z])(?:INSP(?:IRATION|IRATORY|IR)?|INHALE|INHALATION)(?![A-Z])',
       'exp':r'呼气|呼氣|(?<![A-Z])(?:EXP(?:IRATION|IRATORY|IR)?|EXHALE|EXHALATION)(?![A-Z])'}
ENH=r'ARTERIAL|VENOUS|DELAYED|POST[ _-]?IV|增强|增强后|增強|造影|静注|碘|CONTRAST|ENHANC|ANGIO|BOLUS|PERFUSION|IODINE|(?<![A-Z])(?:CE|CECT|C\+|IV|POST|CTA|CTPA)(?![A-Z])'
SPECT=r'能谱|能譜|双能|雙能|SPECTRAL|DUAL[ _-]?ENERGY|MULTI[ _-]?ENERGY|DECT|MONOENERGETIC|KEV|VMI|VNC|GSI|高能|低能|混合能'
BOLUS=('ContrastBolusAgent','ContrastBolusVolume','ContrastBolusStartTime','ContrastBolusIngredient',
       'ContrastBolusRoute','ContrastBolusTotalDose','ContrastBolusAgentSequence','ContrastBolusUsageSequence',
       'ContrastFlowRate','ContrastBolusIngredientConcentration','ContrastBolusAgentAdministered',
       'ContrastBolusAgentDetected','ContrastBolusAgentPhase')
def val(ds,k):
    v=ds.get(k)
    return '' if v is None else str(v).strip()
def tags(headers,k):
    return {val(h,k) for h in headers}
def text(headers,keys):
    return ' '.join(sorted({val(d,k).upper() for d in headers for k in keys}))
SECONDARY_NOTE='原始轴位 CT 带 SECONDARY 标记，请复核重建来源和重建核'

class CatalogError(ValueError):
    """Keep the individual rejections when no selected series survives."""

def image_types(headers):
    """ImageType value 1 describes pixels, value 2 describes examination timing."""
    secondary=False
    flags=set()
    first_bad=None
    for ds in headers:
        raw=ds.get('ImageType') or []
        if isinstance(raw,str):raw=raw.split('\\')
        parts=[str(x).strip().upper() for x in raw]
        invalid={word for word in ('DERIVED','LOCALIZER','REFORMATTED','MIP','MPR','SCOUT','MINIP')
                 if any(word in part for part in parts)}
        if not invalid and any('SECONDARY' in part for part in parts):
            if parts[:3]==['ORIGINAL','SECONDARY','AXIAL'] and not any('SECONDARY' in x for x in parts[3:]):
                secondary=True
            else:
                invalid.add('SECONDARY 且前三项并非 ORIGINAL / SECONDARY / AXIAL')
        if invalid:
            flags.update(invalid)
            if first_bad is None:first_bad=val(ds,'InstanceNumber') or '?'
    return secondary,sorted(flags),first_bad

def image_rejection(route):
    return ('ImageType (0008,0008) · '+'、'.join(route['blocked'])+
            '，异常实例示例 '+route['firstBad']+'。请选择原始轴位 CT')

def evidence(headers):
    ds=headers[0]
    src=text(headers,('SeriesDescription','ImageType','SequenceName','ImageComments','ContrastBolusAgentPhase'))
    protocol=text(headers,('ProtocolName','StudyDescription'))
    both=src+' '+protocol
    roles={k for k,r in ROLES.items() if re.search(r,src)}
    hints={k for k,r in ROLES.items() if re.search(r,protocol)}
    marked=any(val(d,k).upper() not in ('','NONE','NO','0','0.0','[]') for d in headers for k in BOLUS)
    positive=bool(marked or roles & {'arterial','venous','delayed'} or re.search(ENH,src))
    risk=bool(positive or hints & {'arterial','venous','delayed'} or re.search(ENH,protocol))
    kernel=val(ds,'ConvolutionKernel')
    kev=re.search(r'(\d+(?:\.\d+)?)\s*KEV',src)
    rec=('mixed' if re.search(r'混合能|MIXED|BLEND',src) else 'high' if re.search(r'高能|HIGH[ _-]?ENERGY',src)
         else 'low' if re.search(r'低能|LOW[ _-]?ENERGY',src) else kev[1]+' keV' if kev
         else 'spectral' if re.search(SPECT,src) or 'YES' in tags(headers,'MultienergyCTAcquisition')
         else 'lung' if re.search('LUNG|肺窗|肺核|SHARP',src+' '+kernel.upper())
         else 'soft' if re.search(r'SOFT|软组织|(?<![A-Z])MED(?![A-Z])',src) or kernel.upper()=='F20' else 'other')
    spectral=rec not in ('lung','soft','other')
    if not roles and not risk and len(hints)==1 and hints & {'insp','exp'}:roles=hints
    if len(roles)>1 or (roles & {'insp','exp'} and positive):phase='conflict'
    elif roles:phase=next(iter(roles))
    elif positive:phase='enhanced'
    elif not risk and re.search('平扫|平掃|PLAIN|NCCT',both):phase='plain'
    else:phase='unknown'
    times=tags(headers,'AcquisitionTime')
    dates=tags(headers,'AcquisitionDate')
    nums=tags(headers,'AcquisitionNumber')
    def seconds(t):
        if not re.fullmatch(r'(?:[01]\d|2[0-3])[0-5]\d[0-5]\d(?:\.\d+)?',t):return None
        return int(t[:2])*3600+int(t[2:4])*60+float(t[4:])
    sec=[seconds(t) for t in times]
    span=None if None in sec else (min(sec),max(sec))
    def unique(v):return next(iter(v)) if len(v)==1 else ''
    info=dict(phase=phase,phaseLabel=PHASE[phase],reconstruction=rec,reconLabel=RECON.get(rec,rec),
        contrast=positive,contrastRisk=risk,spectral=spectral,spectralRisk=bool(spectral or re.search(SPECT,both)),
        kernel=kernel,kvp=val(ds,'KVP'),number=val(ds,'SeriesNumber'),count=len(headers),
        conflict=phase=='conflict' or bool(roles & {'insp','exp'} and hints & {'insp','exp'} and roles!=hints))
    secondary,blocked,first_bad=image_types(headers)
    info['secondaryAxial']=secondary and not blocked
    info['label']=' · '.join(filter(None,['#'+(info['number'] or '?'),PHASE[phase],info['reconLabel'],kernel,
        info['kvp']+' kVp' if info['kvp'] else '',str(len(headers))+' 层']))
    info['evidence']=[s for ok,s in ((marked,'对比剂字段'),(positive,'增强标记'),(risk and not positive,'检查含增强提示'),
        (info['spectralRisk'],'能谱提示'),(phase in ('insp','exp'),'呼吸标记'),(info['conflict'],'期相冲突')) if ok]
    if info['secondaryAxial']:info['evidence'].append(SECONDARY_NOTE)
    return dict(info=info,patient=val(ds,'PatientID'),study=val(ds,'StudyInstanceUID'),frame=val(ds,'FrameOfReferenceUID'),
                uid=val(ds,'SeriesInstanceUID'),span=span,date=unique(dates),acq=unique(nums),times=times,
                sameMeta=all(len(tags(headers,k))==1 for k in ('SeriesDescription','ProtocolName','KVP')),
                derived=bool(blocked),blocked=blocked,firstBad=first_bad)
def attach(headers):
    record=evidence(headers)
    headers[0]._ct_record=record
    return record['info']
def record(ds):
    return getattr(ds,'_ct_record',None) or evidence([ds])
def validate(a,b,mode):
    for k in ('patient','study'):
        if not a[k] or a[k]!=b[k]:raise ValueError('患者或检查标识不匹配')
    if not a['uid'] or not b['uid'] or a['uid']==b['uid']:raise ValueError('禁止用同一序列配对')
    x,y=a['info'],b['info']
    if any(r['derived'] or not r['sameMeta'] or r['info']['conflict'] for r in (a,b)):
        raise ValueError('衍生图像、重建信息不一致或期相标记冲突，禁止配对')
    if not a['span'] or not b['span'] or a['date']!=b['date'] or not a['date']:
        raise ValueError('采集时间或日期缺失、不一致，禁止配对')
    overlap=max(a['span'][0],b['span'][0])<=min(a['span'][1],b['span'][1])
    if mode=='spectral':
        if not (x['spectral'] and y['spectral'] and x['reconstruction']!=y['reconstruction']) or 'spectral' in (x['reconstruction'],y['reconstruction']):
            raise ValueError('需要明确且不同的能量重建')
        if not (a['acq'] and a['acq']==b['acq'] and a['frame'] and a['frame']==b['frame'] and
                x['phase']==y['phase'] and x['contrast']==y['contrast'] and a['times']&b['times']):
            raise ValueError('能谱对照要求同一采集、时相和坐标系')
        return
    if mode=='respiratory' and any(z['contrastRisk'] or z['spectralRisk'] for z in (x,y)):
        raise ValueError('检测到增强或能谱证据，禁止吸呼配准。请使用增强多期、能谱或单期模式')
    if overlap or not a['acq'] or not b['acq'] or a['acq']==b['acq']:
        raise ValueError('采集时间重叠或采集编号相同、缺失，无法确认独立采集')
    if mode=='respiratory':
        if (x['phase'],y['phase'])!=('insp','exp'):
            raise ValueError('缺少明确的吸气、呼气顺序标记，禁止呼吸配准。可分别计算单期')
    elif mode=='contrast':
        if not (x['phase'],y['phase']) in [('arterial','venous'),('arterial','delayed'),('venous','delayed')] or a['span'][1]>=b['span'][0]:
            raise ValueError('需明确且按采集顺序选择动脉、静脉或延迟期')
        if (x['reconstruction'],x['kvp'],x['kernel'])!=(y['reconstruction'],y['kvp'],y['kernel']):
            raise ValueError('增强对照要求同一重建类型、管电压与核')
    else:raise ValueError('未知配对模式')
def check_pair(i,e):
    validate(record(i),record(e),'respiratory')
def read_header(path):
    try:return pydicom.dcmread(path,stop_before_pixels=True)
    except Exception:return None
def rejection(number,count,reason):
    return f"序列 #{number or '?'} · {count} 个文件 · {reason}"

def catalog(folder,uid=None):
    import preprocess as pp
    groups=defaultdict(list)
    from automatic import status
    if not Path(folder).is_dir():raise CatalogError('工作目录无法访问，请检查路径和读取权限')
    paths=[];archives=0
    for d,_,names in os.walk(folder):
        for f in names:
            if f.lower().endswith(('.zip','.rar','.7z')):archives+=1
            else:paths.append(Path(d)/f)
    count=0
    with ThreadPoolExecutor(4) as pool:
        for i,d in enumerate(pool.map(read_header,paths),1):
            if i==1 or i%32==0 or i==len(paths):status(f'识别期相和重建类型 |{i}/{len(paths)} 文件')
            if d is None:continue
            count+=1
            if d.get('Modality')=='CT':
                groups[(str(Path(d.filename).parent),val(d,'SeriesInstanceUID'))].append(d)
    rows=[];excluded=[];studies={};selected_rejections=[]
    if not groups:
        if not paths and archives:raise CatalogError('目录中只有压缩包，请先解压，再选择包含 CT 切片的文件夹')
        if not paths:raise CatalogError('工作目录为空或无法读取，请选择包含 DICOM 切片的目录')
        if not count:raise CatalogError(f'扫描 {len(paths)} 个文件，未读到有效 DICOM 文件头。请检查文件格式及读取权限')
        raise CatalogError(f'读取到 {count} 个 DICOM 文件，未找到 Modality (0008,0060) 为 CT 的序列')
    for (parent,key),headers in groups.items():
        try:
            r=evidence(headers)
            if r['derived']:
                raise ValueError(image_rejection(r))
            order,q=pp.inspect(headers)
        except (ValueError,TypeError,AttributeError) as e:
            number=val(headers[0],'SeriesNumber')
            reason=str(e) or 'DICOM 标签格式无效'
            detail=rejection(number,len(headers),reason)
            excluded.append(dict(number=number,count=len(headers),reason=reason,detail=detail))
            if key==uid:selected_rejections.append(detail)
            continue
        study=studies.setdefault((r['patient'],r['study']),len(studies)+1)
        dims=[n*s for n,s in zip(q['inputSize'],q['inputSpacing'])]
        r.update(folder=parent,studyIndex=study,profile='standard' if max(dims[:2])<=448 and dims[2]<=416 else 'wide' if max(dims)<=512 else 'native')
        rows.append(r)
    if not rows:
        details=[item['detail'] for item in excluded]
        if len(paths)>count:details.append(f'另有 {len(paths)-count} 个文件未读到有效 DICOM 文件头')
        raise CatalogError(f'共检查 {len(groups)} 组 CT，均未通过导入质控。\n'+'\n'.join(details))
    rows.sort(key=lambda r:(r['studyIndex'],int(r['info']['number'] or 0),r['uid']))
    plans={m:[] for m in MODES}
    def add(m,a,b=None):
        if uid and uid not in (a['uid'],b['uid'] if b else ''):return
        def ref(r):return dict(folder=r['folder'],uid=r['uid'],info=r['info'])
        profile=max([r['profile'] for r in [a,b] if r],key=['standard','wide','native'].index)
        plans[m].append(dict(first=ref(a),second=ref(b) if b else None,profile=profile,study=a['studyIndex']))
    for r in rows:add('single',r)
    for _,group in itertools.groupby(rows,key=lambda r:r['studyIndex']):
        for a,b in itertools.permutations(group,2):
            for mode in ('respiratory','contrast','spectral'):
                if mode=='spectral' and (a['info']['reconstruction']!='mixed',a['uid'])>(b['info']['reconstruction']!='mixed',b['uid']):continue
                try:validate(a,b,mode)
                except ValueError:continue
                add(mode,a,b)
    if not plans['single']:
        raise CatalogError('选定序列未通过导入质控。\n'+'\n'.join(selected_rejections or ['当前目录未找到匹配的序列 UID，请刷新并重新选择']))
    def score(plan):
        x=plan['first']['info']
        return (plan['study'],x['contrast'],x['phase']!='venous',x['reconstruction'] not in ('lung','mixed'),-x['count'])
    for m,items in plans.items():items.sort(key=score)
    default=next(m for m in ('respiratory','spectral','contrast','single') if plans[m])
    return dict(plans=plans,recommended=default,studies=len(studies),read=count,excluded=excluded,
                needsReview=len(studies)>1 or len(plans[default])>1 or default=='respiratory')
