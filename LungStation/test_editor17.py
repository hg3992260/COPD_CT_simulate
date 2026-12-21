"""End-to-end edit and rollback against a local DICOM scan in the offline EXE."""
from pathlib import Path
import hashlib,time,json,sys,shutil
import numpy as np
import test_offline as harness

def configure(profile):
    (profile/'config.json').write_text(json.dumps(dict(dataRoot=str(Path('../吸气').resolve()))),encoding='utf8')
    if len(sys.argv)>5:
        shutil.copytree(Path('build/offline',sys.argv[5],'offline-cache/qct'),profile/'offline-cache/qct')

def check(page,device,profile,cases):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr,timeout=75):
        started=time.time()
        while time.time()-started<timeout:
            if errors:raise RuntimeError(errors)
            if page.evaluate(expr):return
            page.wait_for_timeout(180)
        print(page.inner_text('#qnote'),page.inner_text('#qcBody')[:200],page.locator('#contourDialog #message').text_content())
        raise TimeoutError(expr)
    def click(s):page.locator(s).first.click(timeout=12000)
    def ed(s):return page.locator('#contourDialog #'+s)
    def act(s):ed(s).click(timeout=9000)
    def ready():wait("document.querySelector('#contourDialog').open&&ed.querySelector('#status').textContent!=='载入中…'&&ed.querySelector('#image').clientWidth>50")
    def view():
        folders=list((profile/'temp').glob('lung-view-*'))
        assert len(folders)==1,folders
        return folders[0]
    def labels():return np.load(view()/'RawLobes.npy')
    def hashes():
        return {str(p.relative_to(profile)):hashlib.sha256(p.read_bytes()).hexdigest() for p in profile.glob('offline-cache/qct/*/*.nii.gz')}
    def draw(x,y,offset=0):
        box=ed('image').bounding_box()
        cx=box['x']+(x+.5)*box['width']/w
        cy=box['y']+(y+.5)*box['height']/h
        page.mouse.move(cx,cy)
        page.mouse.down()
        page.mouse.move(cx+offset*box['width']/w,cy,steps=5)
        page.mouse.up()
    def apply():
        act('apply');wait('!'+idle);wait(idle,1200)
        if page.locator('#contourDialog').is_visible():raise AssertionError(ed('message').inner_text())
    idle="document.getElementById('task').hidden"
    wait("window.__FA_READY&&window.lungAtlas?.cases.length>0&&document.getElementById('contourDialog')")
    page.evaluate("()=>{window.ed=document.querySelector('#contourDialog>div').shadowRoot;window.events=[];window.lung.progress(t=>events.push(t))}")
    page.locator('#station x-tab').nth(1).click()
    wait(idle+"&&document.querySelector('#workflow').value==='single'")
    print('DICOM start',time.ctime(),flush=True)
    click('#runQ');wait('!'+idle);wait(idle,2500)
    assert page.locator('#editContour').is_visible(),page.inner_text('#qcBody')[:340]
    auto=labels();cache=hashes()
    info=json.loads((view()/'info.json').read_text())
    z=info['center'][0];_,h,w=auto.shape
    def validate(mask):
        values=[float(v.replace(',','')) for v in page.locator('#summary b').all_inner_texts()]
        hu=np.load(view()/'HU.npy',mmap_mode='r')
        n=np.count_nonzero(mask)
        tlv=float(n*np.prod(info['spacing']))
        laa=float(100*np.count_nonzero((mask>0)&(hu<-950))/n)
        assert abs(values[0]-tlv/1000)<.001 and abs(values[1]-laa)<.001,(values,tlv,laa)
        return [tlv/1000,laa]
    calculated=validate(auto)
    before=page.inner_text('#summary')
    print('Automatic segmentation',before,len(cache),auto.shape,time.ctime())
    click('#boundaryView')
    click('#boundaryDialog #toEditor');ready()
    assert int(ed('z').input_value())==z+1
    y,x=map(int,np.argwhere(auto[z]>0)[len(np.argwhere(auto[z]>0))//2])
    x=int(np.flatnonzero(auto[z,y]>0)[0])
    draw(x,y,-7)
    print('Drag',ed('stats').inner_text(),ed('message').inner_text())
    assert ed('apply').is_enabled()
    act('undo');assert ed('apply').is_disabled()
    act('redo');assert ed('apply').is_enabled()
    act('reset');assert ed('apply').is_disabled()
    act('add');draw(x,y)
    assert ed('apply').is_enabled()
    act('next');ready();act('erase');draw(x,y)
    assert ed('stats').inner_text().startswith('2 层')
    page.keyboard.press('Control+z')
    assert ed('stats').inner_text().startswith('1 层')
    act('all');assert ed('apply').is_disabled()
    act('prev');ready()
    act('erase');draw(x+5,y)
    assert ed('apply').is_enabled()
    page.locator('#contourDialog').screenshot(path=str(profile/'editor.png'))
    print('Draft',ed('stats').inner_text(),ed('area').inner_text())
    act('apply');wait('!'+idle);click('#taskStop');wait(idle);ready()
    assert '草稿已保留' in ed('message').inner_text()
    assert np.array_equal(auto,labels()) and page.inner_text('#summary')==before
    act('next');ready();act('prev');ready()
    print('Cancel and resume OK')
    apply()
    edited=labels()
    change=auto!=edited
    assert np.any(change) and np.all(edited[change]==0)
    assert np.array_equal(np.where(change.any((1,2)))[0],[z])
    assert not np.any(np.load(view()/'Lobes.npy')[change])
    assert page.input_value('#mapQ')=='RawLobes' and int(page.input_value('#sliceQ'))==z+1
    after=page.inner_text('#summary')
    actual=validate(edited)
    assert after!=before
    click('#qcView')
    text=page.inner_text('#qcBody')
    assert '手工修订' in text and str(change.sum()) in text,text[-250:]
    click('#qcDismiss')
    click('#boundaryView')
    assert '修订分割' in page.locator('#boundaryDialog #ta').inner_text()
    click('#boundaryDialog #done')
    print('Applied',after,change.sum(),time.ctime())
    click('#editContour');ready()
    assert ed('apply').is_disabled() and ed('all').is_enabled()
    act('all');apply()
    assert np.array_equal(labels(),auto) and before==page.inner_text('#summary') and hashes()==cache
    assert not errors,errors
    assert abs(actual[0]-calculated[0]+change.sum()*np.prod(info['spacing'])/1000)<1e-8
    d=dict(automatic=calculated,corrected=actual,before=before,after=after,modified=int(change.sum()),slice=z+1,deltaML=-float(change.sum()*np.prod(info['spacing'])/1000),restored=True,cacheFiles=len(cache),fresh=not cases)
    (profile/'editor.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
    print('PASS',d)
if __name__=='__main__':
    harness.check=check
    harness.run(configure)
