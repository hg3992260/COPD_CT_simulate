import test_offline as shell
from phase_inventory import roots
from pathlib import Path
import json,time

def config(profile):
    import sys,os
    folder=roots['IN']
    if 'mixed' in sys.argv:
        folder=profile/'mixed'
        folder.mkdir()
        for key in ('IN','EX'):
            for i,p in enumerate(f for f in roots[key].rglob('*') if f.is_file()):
                os.link(p,folder/(key+str(i)+'.dcm'))
    (profile/'config.json').write_text(json.dumps(dict(dataRoot=str(folder),resultsRoot=str(Path('results/v15/six_cases').resolve()))))

def check(page,device,profile,cases):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr):
        for _ in range(500):
            if errors:raise AssertionError(errors)
            if page.evaluate(expr):return
            page.wait_for_timeout(200)
        raise TimeoutError(expr)
    def click(sel):page.locator(sel).first.click()
    wait("window.__FA_READY&&window.lungAtlas?.cases.length==="+('2' if 'mixed' in cases else '1'))
    click('#sample-list .sample')
    wait("!!window.atlasFolder && window.atlasFolder===window.lungAtlas.cases[0].path && window.atlasUid===window.lungAtlas.cases[0].uid")
    if 'mixed' in cases:assert page.evaluate("!!window.atlasUid")
    page.locator('#station x-tab').nth(1).click()
    ready="document.querySelector('#task').hidden && document.querySelector('#workflow').value==='single'"
    wait("document.querySelector('#task').hidden && !!document.querySelector('#workflow').value")
    assert page.locator('#workflow option[value=single]').inner_text().endswith(('2 组' if 'mixed' in cases else '1 组'))
    click('#take')
    wait(ready)
    assert page.locator('#seriesPlan option').count()==1
    print('Loaded active Atlas selection')
    for mode in ['mapped','normalized','native']:
        click('#review')
        page.select_option('#archiveMode',mode)
        click('#archiveList tbody x-button')
        for i in range(1,7):
            if i>1:page.select_option('#cases','CASE_0'+str(i))
            wait("document.querySelector('#task').hidden && document.querySelectorAll('#regional button').length===8")
            assert page.input_value('#cases')=='CASE_0'+str(i)
            assert page.input_value('#variant')==mode
            click('#qcView')
            assert page.locator('#qcBody table').count()==1
            click('#qcDismiss')
        print(mode,'6/6 OK')
    assert not errors,errors
if __name__=='__main__':
    shell.check=check
    shell.run(config)
