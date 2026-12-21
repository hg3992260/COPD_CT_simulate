"""Run real DICOM and phantom cases via the isolated distribution. No pixel data in summaries."""
from pathlib import Path
import json,sys,os,subprocess,time,math
from phase_inventory import roots,ROOT
work=ROOT/'build/routes13'
old=ROOT/'results/phase_testing'
base=ROOT/'build/phase_testing'
dest=ROOT/'results/routes13'
dest.mkdir(parents=True,exist_ok=True)
bundle=Path(os.getenv('LUNG_TEST_DIR',ROOT.parent/'dist/LungStation-Offline-1.3.0-x64'))
def read(p):return json.loads(p.read_text(encoding='utf8'))
def catalog(k):return read(work/(k+'.json'))['plans']
def request(pair,mode):
    a,b=pair['first'],pair['second']
    p=dict(insp=a['folder'],uid=a['uid'],workflow=mode,auto=True,policy='audit',profile=pair['profile'],
           mode='mapped' if mode in ('spectral','single') and pair['profile']=='standard' else 'compare')
    if b:
        k='exp' if mode=='respiratory' else 'other'
        p[k]=b['folder'];p[k+'Uid']=b['uid']
    return p
def invoke(name,p,err=None,save=True):
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('CONDA','PYTHON','VIRTUAL_ENV','PATH','CUDA','TOTALSEG','NNUNET','LUNG_'))}
    run=bundle/'resources/runtime';app=bundle/'resources/app'
    env.update(Path=os.pathsep.join([str(run),str(run/'DLLs'),os.environ['SystemRoot']+'/System32',os.environ['SystemRoot']]),LUNG_CACHE=str(base/'cache'),LUNG_DEVICE='auto',HF_HUB_OFFLINE='1')
    t=time.time();print(name,'start',time.strftime('%H:%M:%S'),flush=True)
    z=subprocess.run([run/'python.exe','-B','-X','utf8',app/'qct.py'],input=json.dumps(p).encode(),env=env,cwd=app,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    log=z.stderr.decode('utf8','replace')
    (work/(name+'.log')).write_text(log,encoding='utf8')
    if err:
        assert z.returncode and err in log.splitlines()[-1],(name,log[-300:])
        r=dict(blocked=True,reason=log.splitlines()[-1])
    else:
        assert not z.returncode,(name,log[-350:])
        r=json.loads(z.stdout)
        r.pop('pics',None)
    r['elapsed']=round(time.time()-t,2)
    print(name,'ok',r['elapsed'],flush=True)
    if save:(dest/(name+'.json')).write_text(json.dumps(r,ensure_ascii=False,allow_nan=False),encoding='utf8')
    return r
def check_regions(data):
    assert len(data)==8
    for row in data.values():
        assert all(math.isfinite(v) for v in row.values())
        assert not set(row)&{'PRMHetero','Coverage','V','Vsd','Jac','ExpTLV','Trap','EI','ExpMLD','Normal','fSAD','Emph','EE'}
        assert abs(row['LAAvol']*100/row['TLV']-row['LAA'])<1e-5
    d=data['whole_lung']
    for k in ('TLV','LAAvol'):
        assert abs(d[k]-data['left_lung'][k]-data['right_lung'][k])<.01
        assert abs(d[k]-sum(v[k] for key,v in data.items() if key.endswith('_lobe')))<.01
    if 'TBV' in d:
        assert abs(d['TBV']-d['ArteryML']-d['VeinML'])<.01
        assert abs(d['TBV']-sum(d[x] for x in ['BV5','BV510','BV1015','BV15plus']))<.01
def check(k,mode,obj):
    assert obj['workflow']==mode
    check_regions(obj['data'])
    assert len(obj['branches'])==obj['data']['whole_lung']['Nbranch']
    if mode=='single':
        n=obj['qc']['insp']['series']['number']
        ref=read(old/((k if k in ('IN','EX') else k+'_'+n)+'.json'))['data']
        for region,d in ref.items():
            assert d.keys()==obj['data'][region].keys()
            for f,v in d.items():assert math.isclose(obj['data'][region][f],v,abs_tol=1e-5,rel_tol=1e-6),(k,region,f,v,obj['data'][region][f])
    else:
        comp=obj['comparisonData']
        check_regions(comp)
        a,b=[obj['qc'][t]['series'] for t in ('insp','other')]
        if mode=='contrast':
            assert a['phase']=='arterial' and b['phase']=='venous'
            assert len(obj['comparisonBranches'])==comp['whole_lung']['Nbranch']
        else:
            assert a['phase']==b['phase']=='venous' and a['reconstruction']=='mixed' and b['reconstruction']=='high'
            assert all(abs(d['TLV']-obj['data'][r]['TLV'])<.001 for r,d in comp.items())
            if k in ('S01','S07','S08','S09'):
                assert abs(comp['whole_lung']['LAA']-read(old/(k+'_fixed.json'))['other_LAA'])<1e-6
def measure(k,m):
    pair=catalog(k)[m][0]
    p=request(pair,m)
    if m=="spectral" and k in ("S02","S03","S04","S05"):p["mode"]="compare"
    name=m+'_'+k
    if (dest/(name+'.json')).exists():r=read(dest/(name+'.json'))
    else:r=invoke(name,p)
    check(k,m,r)
def negatives():
    for k in ['S01','S06','S09']:
        p=request(catalog(k)['contrast'][0],'respiratory')
        invoke('av_'+k,dict(p,preflightOnly=True),'检测到增强')
    invoke('local_pair',dict(insp=str(roots['IN']),exp=str(roots['EX'])),'采集时间')
    invoke('energy_pair',dict(request(catalog('S01')['spectral'][0],'respiratory'),preflightOnly=True),'检测到增强')
    rows=catalog('S06')['single']
    q={r['first']['info']['number']:r['first'] for r in rows}
    invoke('kernel_pair',dict(request(dict(first=q['2'],second=q['3'],profile='wide'),'respiratory'),preflightOnly=True),'检测到增强')
    for j in (2,3):
        p=dict(insp=str(base/'synthetic/1'),exp=str(base/'synthetic'/str(j)),workflow='respiratory',profile='native',mode='native',auto=False)
        r=invoke('respiratory_'+str(j),p)
        d=r['data']['whole_lung']
        assert d['Coverage']>99 and d['Folds']==0 and abs(d['V']-100)<.2 and abs(sum(d[x] for x in ['Normal','Emph','fSAD','EE'])-100)<1e-4
        if j==2:assert all(abs(d[k]-v)<.001 for k,v in read(old/'phantom_2_check.json')['expected'].items())
if __name__=='__main__':
    if sys.argv[1]=='negative':negatives()
    else:
        for k in sys.argv[2:]:measure(k,sys.argv[1])
    print('PASS',flush=True)
