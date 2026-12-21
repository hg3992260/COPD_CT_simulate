"""Run the actual Electron runtime with no system Python, no network and fresh caches."""
import test_offline as shell
from phase_inventory import roots
import time,sys,json,re
def check(page,device,profile,cases):
    def until(expression,seconds=150):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            if page.evaluate(expression):return
            page.wait_for_timeout(250)
        raise RuntimeError(expression)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    until("Boolean(window.__FA_READY&&document.getElementById('checkGpu'))")
    page.locator('#station x-tab').nth(1).click()
    page.locator('#checkGpu').click()
    until("!document.querySelector('#checkGpu').disabled && document.querySelector('#gpuInfo').innerText.includes('PyTorch ')")
    msg=page.locator('#gpuInfo').inner_text()
    print(msg,flush=True)
    assert '2.11.0+cu128' in msg and '12.8' in msg
    if device=='cpu':assert 'CPU' in msg and '未发现' in msg
    else:assert 'GPU' in msg and '三维卷积通过' in msg
    page.screenshot(path=str(profile/'devices.png'))
    if 'probe' in cases:return
    page.evaluate("p=>{window.atlasFolder=p;window.atlasUid='';window.msgs=[];window.lung.progress(m=>window.msgs.push(m));document.getElementById('take').click()}",str(roots['IN']))
    until("document.querySelector('#workflow').value==='single'")
    assert page.input_value('#deviceQ')=='auto'
    start=time.monotonic()
    page.locator('#runQ').click()
    until("document.getElementById('runQ').textContent==='开始计算'",1800)
    if page.locator('#qcPanel').is_visible():raise AssertionError(page.locator('#qcBody').inner_text()[:350])
    assert page.locator('#regional button').count()==8
    assert page.locator('#mapQ option').count()==3
    assert page.evaluate("window.msgs.some(m=>m.includes('PyTorch 2.11.0'))")
    dev=[f.read_text() for f in profile.glob('offline-cache/qct/*/*.device')]
    assert dev==[device]*3,dev
    summary=' '.join(page.locator('#summary').inner_text().split())
    x=float(re.search(r'([0-9.]+) %',summary)[1])
    assert abs(x-7.11912667)<.1
    assert not errors,errors
    print('PASS',device,round(time.monotonic()-start,2),summary,dev,flush=True)
    (profile/'rtx.json').write_text(json.dumps(dict(diagnostic=msg,summary=summary,LAA=x,device=dev,seconds=round(time.monotonic()-start,2)),ensure_ascii=False),encoding='utf8')
if __name__=='__main__':
    shell.check=check
    shell.run()
