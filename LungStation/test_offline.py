"""Black-box EXE regression. The test harness lives outside the installed application."""
from pathlib import Path
import os,sys,json,time,subprocess,base64,tempfile,math
from io import BytesIO
from PIL import Image
from playwright.sync_api import sync_playwright
from contextlib import suppress
import numpy as np
from scipy import stats

def verify(obj,case):
    data=obj['data'];q=obj['qc']['insp']
    assert len(data)==8 and q['mode']=='mapped' and q['outputSize']==[448,448,416]
    assert len(q['comparison'])==8
    w=data['whole_lung']
    assert 'fSAD' not in w and len(obj['branches'])==w['Nbranch']
    ref=json.loads(Path('results/grid_study',case,'mapped/result.json').read_text(encoding='utf8'))['data']
    values=[]
    for k,row in data.items():
        assert math.isclose(row['LAA'],100*row['LAAvol']/row['TLV'],abs_tol=1e-6)
        for field in sorted(set(row)|set(ref[k])):
            a=ref[k].get(field);b=row.get(field)
            assert b is None or math.isfinite(b)
            values.append(dict(case=case,region=k,key=field,reference=a,actual=b,delta=b-a if a!=None and b!=None else None))
    for key in ['LAAvol','TLV']:
        for group in [list(data)[1:3],list(data)[3:]]:
            assert math.isclose(w[key],sum(data[k][key] for k in group),abs_tol=.001)
    assert math.isclose(w['TBV'],w['ArteryML']+w['VeinML'],abs_tol=.001)
    assert math.isclose(w['TBV'],sum(w[n] for n in ('BV5','BV510','BV1015','BV15plus')),abs_tol=.001)
    fit=[r for r in obj['branches'] if 6<=r['Pi']<=20]
    line=stats.linregress([r['Pi'] for r in fit],np.sqrt([r['WA'] for r in fit]))
    assert np.isclose(w['Pi10'],line.intercept+line.slope*10)
    delta=w['LAA']-ref['whole_lung']['LAA']
    if obj.get('boundary'):
        assert q['quantificationMask']=='original'
        smooth=obj['boundary']['data']['whole_lung']
        assert abs(smooth['LAA']-w['LAA']-obj['boundary']['deltaPP'])<1e-6
        assert abs(delta)<.1
    elif 'refinement' in q:
        refit=q['refinement']
        assert np.isclose(refit['mappedLAA'],w['LAA'],atol=1e-6)
        assert abs(delta-refit['delta_pp'])<.1,delta
        if abs(refit['delta_pp'])>.1:assert any('边界调整' in msg for msg in q['warnings'])
    else:assert abs(delta)<.1,delta
    return dict(case=case,LAA=w['LAA'],delta=delta,n=len(w),branches=w['Nbranch'],measurements=values)

def check(page,device,profile,cases):
    def until(code,n=1200):
        for _ in range(n):
            if page.evaluate(code):return
            page.wait_for_timeout(100)
        raise AssertionError(code)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    until('Boolean(window.lung && document.getElementById("cases") && window.__FA_READY)')
    print('Viewer ready',flush=True)
    assert page.locator('#station x-tab').count()==2
    for i in [1,0,1]:page.locator('#station x-tab').nth(i).click()
    page.wait_for_selector('#qct')
    request='cpu' if device=='cpu' and 'standalone' in profile.name else 'auto'
    page.select_option('#deviceQ',request)
    assert page.locator('#qcMode').input_value()=='mapped'
    assert not page.locator('#cases').is_visible()
    page.evaluate('()=>{window.runlog=[];window.lung.progress(t=>window.runlog.push(t))}')
    for case in cases:
        p=json.loads(Path('results/JNDX',case,'input.json').read_text())
        p.update(mode='mapped',profile='standard',policy='audit',auto=True,device=request)
        start=time.monotonic()
        print(case,'start',time.strftime('%H:%M:%S'),flush=True)
        page.evaluate("""p=>{window.runlog=[];window.doneQ=null;window.lung.run(p).then(x=>{window.doneQ=x}).catch(e=>{window.doneQ={error:e.message}})}""",p)
        for t in range(5400):
            state=page.evaluate("()=>[!!window.doneQ, window.runlog.splice(0)]")
            for s in state[1]:print(s,flush=True)
            if state[0]:break
            page.wait_for_timeout(1000)
        else:raise TimeoutError(case)
        res=page.evaluate("()=>{const {pics,...obj}=window.doneQ;return obj}")
        if 'error' in res:raise RuntimeError(res['error'])
        result=verify(res,case)
        for axis,key in enumerate(['Lobes','Tree','LAA']):
            b=page.evaluate('args=>window.lung.slice(args)',[key,axis,res['stack']['center'][axis],['mix','map','ct'][axis]])
            Image.open(BytesIO(base64.b64decode(b))).verify()
        result['seconds']=round(time.monotonic()-start,2)
        paths=list((profile/'offline-cache/qct').glob('*/*.device'))
        devices=[p.read_text() for p in paths]
        assert len(devices)>=3 and set(devices)=={device},devices
        result['device']=device
        print({k:v for k,v in result.items() if k!='measurements'},flush=True)
        (profile/(case+'.json')).write_text(json.dumps(result),encoding='utf8')
    assert not errors,errors
    print('OK',len(cases),device,flush=True)

def run(setup=None):
    folder,device,port,tag,*cases=sys.argv[1:]
    exe=Path(folder,'LungStation.exe').resolve()
    profile=Path('build/offline',tag).resolve()
    profile.mkdir(parents=True,exist_ok=False)
    if setup:setup(profile)
    tmp=profile/'temp';tmp.mkdir()
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('CONDA','PYTHON','VIRTUAL_ENV','PATH','ELECTRON_','CUDA','TOTALSEG','NNUNET','LUNG_'))}
    win=Path(os.environ['SystemRoot'])
    env.update(Path=str(win/'System32')+';'+str(win),TEMP=str(tmp),TMP=str(tmp),PYTHONHOME='X:/missing',PYTHONPATH='X:/missing',PIP_NO_INDEX='1')
    if device=='cpu':env.update(CUDA_VISIBLE_DEVICES='-1')
    startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
    with (profile/'trace.log').open('w') as f:
        proc=subprocess.Popen([str(exe),'--remote-debugging-port='+port,'--user-data-dir='+str(profile),'--disable-background-networking',
            '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']+(['--disable-gpu'] if device=='cpu' else []),
            env=env,cwd=exe.parent,startupinfo=startup,stdout=f,stderr=f)
        try:
            with sync_playwright() as pw:
                for _ in range(80):
                    if proc.poll()!=None:raise RuntimeError(proc.returncode)
                    try:browser=pw.chromium.connect_over_cdp('http://127.0.0.1:'+port,timeout=1000);break
                    except Exception:time.sleep(.4)
                else:raise RuntimeError('app did not start')
                page=browser.contexts[0].pages[0]
                try:check(page,device,profile,cases)
                finally:
                    with suppress(Exception):page.evaluate('()=>{setTimeout(()=>window.fa.win.close(),150)}')
        finally:
            try:proc.wait(timeout=6)
            except subprocess.TimeoutExpired:subprocess.run(['taskkill.exe','/T','/F','/PID',str(proc.pid)],capture_output=True)
        assert not list(tmp.glob('lung-view-*'))
        print('Clean exit OK')
if __name__=='__main__':run()
