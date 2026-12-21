"""Exercise the built EXE with a separate Chromium profile on loopback."""
from pathlib import Path
import os,json,subprocess,time,tempfile,sys,base64
from playwright.sync_api import sync_playwright
from PIL import Image
from io import BytesIO
def check(app):
    with sync_playwright() as pw:
        for _ in range(40):
            if app.poll()!=None:raise RuntimeError('app exited '+str(app.returncode))
            try:browser=pw.chromium.connect_over_cdp('http://127.0.0.1:19538',timeout=1500);break
            except Exception:time.sleep(.4)
        else:raise RuntimeError('app not ready')
        ctx=browser.contexts[0]
        page=ctx.pages[0];errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        def until(code):
            for _ in range(650):
                if page.evaluate(code):return
                page.wait_for_timeout(100)
            raise AssertionError(code)
        until('Boolean(window.lung && document.getElementById("cases") && window.__FA_READY)')
        assert page.locator('#station x-tab').count()==2
        print('Atlas ready')
        for i in [1,0,1]:page.locator('#station x-tab').nth(i).click()
        page.wait_for_selector('#qct')
        page.locator('#review').click()
        for _ in range(50):
            if len(ctx.pages)>1:break
            page.wait_for_timeout(100)
        tab=ctx.pages[-1]
        tab.wait_for_selector('#main tbody tr')
        assert tab.locator('#main tbody tr').count()==6
        tab.select_option('#subject','CASE_04')
        assert '7.208' in tab.inner_text('#insight')
        tab.select_option('#who','CASE_01')
        tab.check('#empty')
        assert tab.locator('#detail tbody tr').count()==167
        tab.select_option('#where','right_lung')
        assert tab.locator('#detail tbody tr').count()==11
        tab.fill('#find','LAAvol')
        assert tab.locator('#detail tbody tr').count()==1
        tab.screenshot(path='logs/comparison.png')
        tab.close()
        print('Comparison OK')
        for i in range(1,7):
            case='CASE_0'+str(i)
            for variant in ['native','normalized','mapped']:
                page.evaluate("""([c,v])=>{const sel=document.querySelector('#cases');sel.value=c;document.getElementById('variant').value=v;sel.dispatchEvent(new Event('change'))}""",[case,variant])
                until("!document.getElementById('cases').disabled")
                assert not page.locator('#qcPanel').is_visible(),page.inner_text('#qcBody')
                loc=Path('results')/('JNDX' if variant=='native' else 'grid_study')/case
                if variant=='mapped':loc=loc/'mapped'
                ref=json.loads((loc/'result.json').read_text(encoding='utf8'))['data']['whole_lung']['LAA']
                assert abs(float(page.locator('#summary b').nth(1).inner_text())-ref)<.00051
                assert page.locator('#preview img').count()==1
                if i==1 and variant=='mapped':
                    page.screenshot(path='logs/windows.png')
                    page.locator('#qcView').click()
                    assert '五叶 Dice' in page.inner_text('#qcBody')
                    page.locator('#qcDismiss').click()
            print(case,'3 variants OK')
        assert not errors,errors
        if '--live' in sys.argv:
            p=json.loads(Path('results/JNDX/CASE_06/input.json').read_text())
            p.update(mode='mapped',profile='standard',policy='audit',auto=True)
            result=page.evaluate("""async p=>{const r=await window.lung.run(p);return [r.data.whole_lung.LAA,r.stack]}""",p)
            assert abs(result[0]-ref)<.001
            for axis,layer in enumerate(('Lobes','Tree','LAA')):
                b=page.evaluate('args=>window.lung.slice(args)',[layer,axis,result[1]['center'][axis],['mix','ct','map'][axis]])
                Image.open(BytesIO(base64.b64decode(b))).verify()
            print('DICOM + mapped segmentation cache + three axes OK',result[0])
        page.evaluate("() => {setTimeout(()=>window.fa.win.close(),150)}")
if __name__=='__main__':
    release='--release' in sys.argv
    exe=Path(Path('build/offline/release.txt').read_text(encoding='utf8'),'LungStation.exe') if release else Path('../dist/LungStation-win-x64/LungStation.exe').resolve()
    env=dict(os.environ);env.pop('ELECTRON_RUN_AS_NODE',None)
    if release:
        env={k:v for k,v in env.items() if not k.upper().startswith(('CONDA','PYTHON','VIRTUAL_ENV','PATH','CUDA','TOTALSEG','NNUNET','LUNG_'))}
        env['Path']=os.environ['SystemRoot']+'/System32;'+os.environ['SystemRoot']
        profile=str(Path('build/offline/releaseUI').resolve())
        Path(profile).mkdir(exist_ok=True)
        Path(profile,'config.json').write_text(json.dumps(dict(resultsRoot=str(Path('results').resolve()))),encoding='utf8')
    else:profile=tempfile.mkdtemp(prefix='lungstation-check-')
    startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
    with open('logs/win-test.log','w') as f:
        before=set(Path(tempfile.gettempdir()).glob('lung-view-*'))
        proc=subprocess.Popen([str(exe),'--remote-debugging-port=19538','--user-data-dir='+profile],env=env,startupinfo=startup,stdout=f,stderr=f)
        try:check(proc)
        finally:
            try:proc.wait(timeout=3)
            except subprocess.TimeoutExpired:subprocess.run(['taskkill.exe','/T','/F','/PID',str(proc.pid)],capture_output=True)
        assert not set(Path(tempfile.gettempdir()).glob('lung-view-*'))-before
        print('Clean exit OK')
