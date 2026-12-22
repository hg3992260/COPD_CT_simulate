"""Offline desktop tests against an authorized DICOM folder or local input.json."""
from pathlib import Path
import json,sys,time
import test_offline as harness

def params():
    src=Path(sys.argv[5]).resolve()
    return json.loads(src.read_text(encoding='utf8')) if src.is_file() else dict(insp=str(src))

def configure(profile):
    (profile/'config.json').write_text(json.dumps(dict(dataRoot=params()['insp'])),encoding='utf8')

def check(page,device,profile,args):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr,timeout=150):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if errors:raise RuntimeError(errors)
            if page.evaluate(expr):return
            page.wait_for_timeout(220)
        raise TimeoutError(expr)
    def click(s):page.locator(s).first.click(timeout=15000)
    idle="document.getElementById('task').hidden"
    wait("window.__FA_READY&&window.lungAtlas?.cases.length>0&&document.getElementById('contourDialog')")
    page.evaluate("""()=>{window.ed=document.querySelector('#contourDialog>div').shadowRoot;window.br=document.querySelector('#boundaryDialog>div').shadowRoot;window.events=[];window.lung.progress(t=>{if(!t.startsWith('@'))events.push(t)})}""")
    page.locator('#station x-tab').nth(1).click()
    wait(idle+"&&document.querySelector('#workflow').value!==''")
    if params().get('uid') and (page.locator('#seriesPlan option').count()>1 or page.input_value('#workflow')!='single'):
        page.evaluate("p=>{window.atlasFolder=p.insp;window.atlasUid=p.uid;document.getElementById('take').click()}",params())
        wait(idle+"&&document.querySelector('#workflow').value==='single'")
    assert page.input_value('#lobeMode')=='fast' and page.input_value('#qcMode')=='mapped'
    assert not (profile/'offline-cache/qct').exists()
    primary='fine' if 'reverse' in args else 'fast'
    page.select_option('#lobeMode','dual')
    page.select_option('#lobePrimary',primary)
    def run():
        print('START',page.input_value('#lobeMode'),primary,time.ctime(),flush=True)
        click('#runQ');wait('!'+idle);wait(idle,5400)
        if page.locator('#qcPanel').is_visible():raise RuntimeError(page.inner_text('#qcBody')[:280])
        print('DONE',page.inner_text('#summary'),time.ctime(),flush=True)
        assert page.locator('#regional button').count()==8
    if 'finefirst' in args:
        import numpy as np,hashlib
        page.select_option('#lobeMode','fine')
        page.uncheck('#refineQ')
        run()
        folder,=(profile/'temp').glob('lung-view-*')
        baseline=hashlib.sha256(np.load(folder/'Lobes.npy',mmap_mode='r')).hexdigest()
        assert not page.locator('#modelBoundary').is_visible() and page.locator('#editContour').is_visible()
        assert len(list((profile/'offline-cache/qct').glob('*/fine291.device')))==1
        assert len(list((profile/'offline-cache/qct').glob('*/anatomy.device')))==1
        page.check('#refineQ')
        page.select_option('#lobeMode','dual')
        print('Fine-first cold inference PASS',time.ctime(),flush=True)
    run()
    if 'finefirst' in args:
        folder,=(profile/'temp').glob('lung-view-*')
        test='RawLobes' if primary=='fine' else 'ReferenceLobes'
        assert baseline==hashlib.sha256(np.load(folder/(test+'.npy'),mmap_mode='r')).hexdigest()
    from verify_gui18 import review
    review(page,profile,device,args,primary,click,wait,idle,run)
    assert not errors,errors
    print('PASS',time.ctime())

if __name__=='__main__':
    harness.check=check
    harness.run(configure)
