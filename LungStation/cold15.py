"""Drive the installed Electron executable with one pristine profile per observation."""
import json,time,hashlib,shutil,sys,traceback,os
from pathlib import Path
import test_offline as shell
base=Path('results/cold15')
install=Path(Path('results/v15/installed.txt').read_text(encoding='utf8').strip())
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(p,obj):p.write_text(json.dumps(obj,allow_nan=False,ensure_ascii=False,indent=2),encoding='utf8')
def check(page,device,profile,cases):
    name,mode=cases
    empty=profile/'offline-cache/qct'
    assert not empty.exists() or not any(empty.iterdir())
    dest=base/name/mode
    dest.mkdir(parents=True,exist_ok=True)
    request=json.loads(Path('results/JNDX',name,'input.json').read_text())
    assert set(request)=={'insp','uid'}
    request.update(workflow='single',auto=True,device='auto',mode='mapped',profile='standard',policy='audit',refineLobes=mode=='on')
    start=time.time()
    for _ in range(300):
        if page.evaluate("!!window.lung && !!window.__FA_READY"):break
        page.wait_for_timeout(200)
    page.locator('#station x-tab').nth(1).click()
    page.evaluate("""p=>{
     window.msgs=[];window.lung.progress(s=>window.msgs.push(s))
     window.lung.run(p).then(r=>window.res=r).catch(e=>window.res={error:e.message})
    }""",request)
    with (dest/'events.log').open('w',encoding='utf8') as log:
        for _ in range(4800):
            done,msgs=page.evaluate('()=>[!!window.res,window.msgs.splice(0)]')
            for m in msgs:
                if not m.startswith('@'):print(round(time.time()-start,1),m,file=log,flush=True)
            if done:break
            page.wait_for_timeout(1000)
        else:raise TimeoutError(name)
    res=page.evaluate("()=>{const {pics,...obj}=window.res;return obj}")
    if 'error' in res:raise RuntimeError(res['error'])
    save(dest/'output.json',res)
    views=list((profile/'temp').glob('lung-view-*/Lobes.npy'))
    assert len(views)==1,views
    shutil.copyfile(views[0],dest/'lobes.npy')
    import numpy as np
    masks=np.load(dest/'lobes.npy',mmap_mode='r')
    q=res['qc']['insp']
    assert masks.shape==tuple(res['stack']['shape']) and set(np.unique(masks))==set(range(6))
    assert q['mode']=='mapped' and ('refinement' in q)==request['refineLobes']
    assert len(res['data'])==8
    files=sorted(empty.glob('*/*.device'))
    assert len(files)==3
    evidence=[]
    for f in files:
        mask=f.with_suffix('.nii.gz')
        assert mask.stat().st_mtime>=start-2 and (f.parent/'inference.log').exists()
        evidence.append(dict(name=f.stem,folder=f.parent.name,device=f.read_text(),sha256=digest(mask)))
    events=(dest/'events.log').read_text(encoding='utf8')
    assert events.count('PyTorch ')>=2 and '分块' in events
    proof=dict(case=name,mode=mode,emptyAtStart=True,profile=profile.name,seconds=round(time.time()-start,2),
        start=start,exe=digest(install/'LungStation.exe'),inferences=evidence,blocks=events.count('分块'),
        labelHash=digest(dest/'lobes.npy'),LAA=res['data']['whole_lung']['LAA'])
    save(dest/'proof.json',proof)
    print('FINISHED',name,mode,proof['seconds'],proof['LAA'],[x['device'] for x in evidence],flush=True)
if __name__=='__main__':
    shell.check=check
    for n in [4,1,2,3,5,6]:
        name='CASE_%02d'%n
        for mode in ['off','on']:
            if (base/name/mode/'proof.json').exists():continue
            for attempt in range(2):
                tag='cold15_'+name+'_'+mode+'_'+str(time.time_ns())
                sys.argv=['cold15.py',str(install),'gpu','19685',tag,name,mode]
                print('START',name,mode,tag,time.strftime('%H:%M:%S'),flush=True)
                try:
                    shell.run()
                    break
                except Exception:
                    traceback.print_exc()
                    if (base/name/mode/'proof.json').exists():break
                    time.sleep(3)
            else:print('FAILED',name,mode,flush=True)
    print('END',flush=True)
