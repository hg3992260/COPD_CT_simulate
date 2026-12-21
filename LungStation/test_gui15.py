"""Exercise the offline EXE through real controls with an isolated local configuration."""
from pathlib import Path
import time,json,re
from phase_inventory import roots
import test_offline as shell

def configure(profile):
    params=dict(dataRoot=str(roots['IN']),resultsRoot=str(Path('results').resolve()))
    (profile/'config.json').write_text(json.dumps(params),encoding='utf8')

def check(page,device,profile,cases):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr,seconds=90):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            if errors:raise AssertionError(errors)
            if page.evaluate(expr):return
            page.wait_for_timeout(250)
        print(page.locator('#qnote').inner_text(),page.locator('#qcBody').inner_text()[:200])
        raise AssertionError(expr)
    def click(sel):page.locator(sel).first.click(timeout=15000)
    def snap(name):page.screenshot(path=str(profile/(name+'.png')))
    idle="document.getElementById('task').hidden"
    ready=idle+" && document.getElementById('workflow').value==='single'"
    wait("window.__FA_READY && window.lungAtlas?.cases.length>0 && document.getElementById('task')")
    page.evaluate("()=>{window.events=[];window.lung.progress(t=>events.push(t))}")
    page.locator('#station x-tab').nth(1).click()
    wait(ready)
    assert str(roots['IN']) in page.inner_text('#atlasPath')
    assert page.evaluate("events.some(t=>t.endsWith('文件'))")
    print('Atlas root auto discovery PASS')
    click('#atlasBrowse')
    click('#atlasList tbody x-button')
    wait(ready)
    click('#qcView')
    wait("document.querySelector('#qcPanel').open")
    assert page.locator('.qcSummary').count()==1 and not page.is_disabled('#qcCsv')
    click('#qcDismiss')
    click('#review')
    assert page.locator('#archiveList tbody tr').count()==6
    for mode in ['normalized','native','mapped']:
        page.select_option('#archiveMode',mode)
        assert page.locator('#archiveList tbody x-button').count()==6
    snap('archives')
    click('#archiveList tbody x-button')
    wait(idle+" && document.querySelectorAll('#regional button').length===8")
    assert page.input_value('#cases')=='CASE_01'
    click('#qcView')
    assert page.locator('#qcBody table').count()
    click('#qcDismiss')
    click('#template')
    assert page.locator('#tplList tbody tr').count()>150
    page.select_option('#tplArea','whole_lung')
    click('#tplNone')
    page.fill('#tplFind','Pi10')
    click('#tplAll')
    assert '已选 1 ' in page.inner_text('#tplCount')
    snap('template')
    click('#templatePage .dismiss')
    print('Archive, template and QC PASS')
    click('#runQ')
    click('#taskStop')
    wait(idle)
    assert '停止' in page.inner_text('#qnote')
    print('Cancellation PASS')
    if 'quick' in cases:return
    start=time.monotonic()
    click('#runQ')
    wait("events.some(t=>t.endsWith('分块'))",1000)
    wait("Boolean(document.querySelector('#taskProcess').innerText)")
    snap('progress')
    wait(idle,2400)
    assert page.locator('#regional button').count()==8, page.inner_text('#qcBody')[:300]
    assert page.locator('#mapQ option').count()==(4 if page.locator('#boundaryView').is_visible() else 3)
    click('#qcView')
    text=page.inner_text('#qcBody')
    assert '8 点' in text and '右下叶' in text
    snap('quality')
    if page.locator('#boundaryView').count():
        click('#qcDismiss')
        initial=page.inner_text('#summary')
        click('#boundaryView')
        wait("document.querySelector('#boundaryDialog>div').shadowRoot.querySelector('#msg').textContent===''")
        click('#boundaryDialog #numbers')
        assert page.locator('#boundaryDialog tbody tr').count()>=120
        click('#boundaryDialog #done')
        assert page.inner_text('#summary')==initial
        print('Boundary comparison PASS')
    dev=[f.read_text() for f in profile.glob('offline-cache/qct/*/*.device')]
    assert dev==[device]*3,dev
    summary=' '.join(page.locator('#summary').inner_text().split())
    x=float(re.search(r'([0-9.]+) %',summary)[1])
    stats=dict(summary=summary,device=dev,LAA=x,seconds=round(time.monotonic()-start,2),tiles=page.evaluate("events.filter(t=>t.endsWith('分块')).length"))
    print(stats)
    (profile/'rtx.json').write_text(json.dumps(stats,ensure_ascii=False),encoding='utf8')
    assert abs(x-7.11912667)<.1,x
    assert not errors,errors
    print('PASS')
if __name__=='__main__':
    shell.check=check
    shell.run(configure)
