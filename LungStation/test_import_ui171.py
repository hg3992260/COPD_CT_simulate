"""Exercise the rejected-only and partially usable discovery UI with synthetic CT headers."""
import json
from pathlib import Path
from test_import171 import fixture
import test_offline as harness

def setup(profile):
    fixture(profile/'demo',10)
    fixture(profile/'reject',11,'MPR')
    fixture(profile/'reject',12,gap=True)
    fixture(profile/'mix',21,'MPR')
    fixture(profile/'mix',22)
    (profile/'config.json').write_text(json.dumps({'dataRoot':str(profile/'demo')}),encoding='utf8')

def check(page,device,profile,cases):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr):
        for _ in range(400):
            if errors:raise RuntimeError(errors)
            if page.evaluate(expr):return
            page.wait_for_timeout(250)
        raise TimeoutError(expr)
    idle="document.querySelector('#task').hidden"
    wait("window.__FA_READY && window.lungAtlas?.cases.length && document.getElementById('task')")
    page.locator('#station x-tab').nth(1).click()
    wait(idle+" && document.querySelector('#workflow').value==='single'")
    assert 'SECONDARY' in page.inner_text('#routeInfo')
    def scan(name):
        page.evaluate("p=>{window.lungAtlas.root=p;window.atlasFolder=p;window.atlasUid='';document.querySelector('#take').click()}",str(profile/name))
    scan('reject')
    wait(idle+" && document.querySelector('#qcPanel').open")
    msg=page.inner_text('#qcBody')
    print(msg)
    assert all(key in msg for key in ('#11','MPR','#12','2.5000 mm','1.2500 mm'))
    assert 'remote method' not in msg and 'ValueError' not in msg
    page.locator('#qcPanel').screenshot(path=str(profile/'rejected.png'))
    page.locator('#qcDismiss').click()
    scan('mix')
    wait(idle+" && !document.querySelector('#excludedCT').hidden")
    page.locator('#excludedCT summary').click()
    assert 'MPR' in page.inner_text('#excludedCT') and '#21' in page.inner_text('#excludedCT')
    assert '#22' in page.inner_text('#routeInfo')
    page.locator('#qcOnly').click()
    wait(idle+" && document.querySelector('#qcPanel').open")
    body=page.inner_text('#qcBody')
    assert 'ORIGINAL / SECONDARY / AXIAL' in body and '复核重建来源' in body,body[:200]
    assert not errors
    print('PASS rejected series, mixed directory and SECONDARY preflight')
if __name__=='__main__':
    harness.check=check
    harness.run(setup)
