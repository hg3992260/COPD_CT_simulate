"""Run the shipping interpreter and unmodified analysis entry point. Store only coded summaries."""
import sys,os,json,subprocess,time,math
from pathlib import Path
from phase_inventory import ROOT,roots
out=ROOT/'results/phase_testing'
work=ROOT/'build/phase_testing'
app=ROOT.parent/'dist/LungStation-Offline-x64/resources/app'
py=app.parent/'runtime/python.exe'
def spawn(key,request,pre=False):
    out.mkdir(parents=True,exist_ok=True);work.mkdir(parents=True,exist_ok=True)
    label=key+('_qc' if pre else '')
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('CONDA','PYTHON','VIRTUAL_ENV','PATH','CUDA','TOTALSEG','NNUNET','LUNG_'))}
    env.update(Path=os.pathsep.join([str(py.parent),str(py.parent/'DLLs'),os.environ['SystemRoot']+'/System32',os.environ['SystemRoot']]),LUNG_CACHE=str(work/'cache'),LUNG_DEVICE='auto',MPLBACKEND='Agg',HF_HUB_OFFLINE='1')
    request=dict(auto=True,policy='audit',profile='standard',mode='compare' if request.get('exp') else 'mapped',preflightOnly=pre)|request
    start=time.time()
    print(label,time.strftime('%H:%M:%S'),'start',flush=True)
    with (work/(label+'.log')).open('wb') as log:
        p=subprocess.run([str(py),'-B','-X','utf8',str(app/'qct.py')],input=json.dumps(request).encode(),env=env,cwd=app,stdout=subprocess.PIPE,stderr=log)
    if p.returncode:
        msg=(work/(label+'.log')).read_text(encoding='utf8',errors='replace').strip().splitlines()[-1]
        if not msg.startswith('ValueError:') or ':\\' in msg:msg='计算异常，见本机受限日志'
        res={'status':'blocked','reason':msg}
    else:
        res=json.loads(p.stdout);res.pop('pics',None)
        res['status']='ok'
        if 'data' in res:
            d=res['data']['whole_lung']
            assert math.isclose(d['LAA'],100*d['LAAvol']/d['TLV'],abs_tol=1e-6)
            assert all(math.isfinite(x) for v in res['data'].values() for x in v.values())
            if request['auto']:
                for k in ('TLV','LAAvol'):
                    for group in [['left_lung','right_lung'],[r for r in res['data'] if r.endswith('_lobe')]]:
                        assert math.isclose(sum(res['data'][j][k] for j in group if j in res['data']),d[k],abs_tol=.01)
                assert math.isclose(d['TBV'],d['ArteryML']+d['VeinML'],abs_tol=.01)
                assert d['Nbranch']==len(res['branches'])
            if not request.get('exp'):assert not {'V','fSAD','ExpTLV','Jac','Trap'}&set(d)
    res.update(elapsed=round(time.time()-start,2),key=label)
    (out/(label+'.json')).write_text(json.dumps(res,ensure_ascii=False,allow_nan=False),encoding='utf8')
    print(label,res['status'],res.get('reason',''),res['elapsed'],len(res.get('data',{})),res.get('data',{}).get('whole_lung',{}).get('TLV'),flush=True)
    return res
if __name__=='__main__':
    a,b=map(lambda k:str(roots[k]),('IN','EX'))
    spawn('local_dual',dict(insp=a,exp=b))
    for k in ['IN','EX']:
        spawn(k,dict(insp=str(roots[k])))
