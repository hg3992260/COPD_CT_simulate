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
    info['label']=' · '.join(filter(None,['#'+(info['number'] or '?'),PHASE[phase],info['reconLabel'],kernel,
        info['kvp']+' kVp' if info['kvp'] else '',str(len(headers))+' 层']))
    info['evidence']=[s for ok,s in ((marked,'对比剂字段'),(positive,'增强标记'),(risk and not positive,'检查含增强提示'),
        (info['spectralRisk'],'能谱提示'),(phase in ('insp','exp'),'呼吸标记'),(info['conflict'],'期相冲突')) if ok]
    return dict(info=info,patient=val(ds,'PatientID'),study=val(ds,'StudyInstanceUID'),frame=val(ds,'FrameOfReferenceUID'),
                uid=val(ds,'SeriesInstanceUID'),span=span,date=unique(dates),acq=unique(nums),times=times,
                sameMeta=all(len(tags(headers,k))==1 for k in ('SeriesDescription','ProtocolName','KVP')),
                derived=bool(re.search(r'DERIVED|SECONDARY|LOCALIZER|REFORMATTED|MIP|MPR',text(headers,('ImageType',)))))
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
def catalog(folder,uid=None):
    import preprocess as pp
    groups=defaultdict(list)
    from automatic import status
    paths=list(Path(d)/f for d,_,names in os.walk(folder) for f in names if not f.lower().endswith(('.zip','.rar','.7z')))
    count=0
    with ThreadPoolExecutor(4) as pool:
        for i,d in enumerate(pool.map(read_header,paths),1):
            if i==1 or i%32==0 or i==len(paths):status(f'识别期相和重建类型 |{i}/{len(paths)} 文件')
            if d is None:continue
            count+=1
            if d.get('Modality')=='CT':
                groups[(str(Path(d.filename).parent),val(d,'SeriesInstanceUID'))].append(d)
    rows=[];excluded=[];studies={}
    for (parent,key),headers in groups.items():
        try:
            order,q=pp.inspect(headers)
            r=evidence(headers)
            if r['derived']:raise ValueError('衍生序列')
        except (ValueError,TypeError,AttributeError) as e:
            excluded.append(dict(number=val(headers[0],'SeriesNumber'),reason=str(e)));continue
        study=studies.setdefault((r['patient'],r['study']),len(studies)+1)
        dims=[n*s for n,s in zip(q['inputSize'],q['inputSpacing'])]
        r.update(folder=parent,studyIndex=study,profile='standard' if max(dims[:2])<=448 and dims[2]<=416 else 'wide' if max(dims)<=512 else 'native')
        rows.append(r)
    if not rows:raise ValueError('没有通过逐层质控的原始单帧轴位 CT')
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
    if not plans['single']:raise ValueError('指定序列未通过原始 CT 质控')
    def score(plan):
        x=plan['first']['info']
        return (plan['study'],x['contrast'],x['phase']!='venous',x['reconstruction'] not in ('lung','mixed'),-x['count'])
    for m,items in plans.items():items.sort(key=score)
    default=next(m for m in ('respiratory','spectral','contrast','single') if plans[m])
    return dict(plans=plans,recommended=default,studies=len(studies),read=count,excluded=excluded,
                needsReview=len(studies)>1 or len(plans[default])>1 or default=='respiratory')
