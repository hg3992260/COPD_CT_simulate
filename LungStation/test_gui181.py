"""Exercise the packaged import panel with generated DICOM only."""
import sys
from pathlib import Path
import json
import test_offline as harness
from test_source_qc import mock_series,fixture

def configure(profile):
    folder=profile/'mock'
    folder.mkdir()
    mock_series(folder)
    (profile/'config.json').write_text(json.dumps(dict(dataRoot=str(folder))),encoding='utf8')

def check(page,device,profile,args):
    page.set_viewport_size({"width":1680,"height":1330})
    errors=[]
    page.on('pageerror',lambda err:errors.append(str(err)))
    def wait(expr):
        for _ in range(600):
            if page.evaluate(expr):break
            assert not errors,errors
            page.wait_for_timeout(200)
        else:raise TimeoutError(expr)
        assert not errors,errors
    def click(s):
        page.locator(s).first.click(timeout=15000)
    def text():
        return page.inner_text('#qcBody')
    def close():
        click('#qcDismiss')
        wait("!document.getElementById('qcPanel').open")
    def load(folder):
        page.evaluate("""folder=>{
          window.lungAtlas={root:folder,cases:[{}]}
          window.atlasFolder=folder
          window.atlasUid=''
          document.getElementById('take').click()
        }""",str(folder))
        wait("document.querySelector('#task').hidden")
    def images():
        wait("document.querySelectorAll('.gapPreview img').length===2 && Array.from(document.querySelectorAll('.gapPreview img')).every(i=>i.naturalWidth>0)")
        return page.locator('.gapPreview img').evaluate_all("list=>list.map(i=>i.src)")
    wait("window.__FA_READY&&window.lungAtlas?.cases.length>0")
    page.locator('#station x-tab').nth(1).click()
    wait("document.querySelector('#qcPanel').open")
    assert '实例 118 与 99' in text() and '11.8750' in text() and '无法推断' in text() and '未读到 100–117' in text(),text()
    assert page.input_value('#workflow')==''
    assert not page.locator('#qcSave').evaluate('el=>el.disabled')
    assert page.is_checked('#spacingQC') and page.locator('.forceNow').count()==1
    click('.gapShow')
    first,second=images()
    assert first!=second
    assert '实例 118' in text() and '实例 99' in text()
    page.locator('#qcPanel').screenshot(path=str(profile/'qc181.png'))
    close()
    click('#gapView')
    assert '层距不均' in text()
    close()
    click('#spacingQC')
    wait("document.querySelector('#task').hidden && document.querySelector('#workflow').value==='single'")
    assert '强制计算' in page.inner_text('#routeInfo')
    click('#qcOnly')
    wait("document.querySelector('#qcPanel').open")
    assert '强制计算' in text() and '11.875' in text(),text()
    close()
    click('#spacingQC')
    wait("document.querySelector('#qcPanel').open")
    assert '无法推断' in text()
    close()
    assert not (profile/'offline-cache/qct').exists()
    print('PASS 243 files, non-integral gap, two original previews, computation blocked',flush=True)
    multi=profile/'multi'
    multi.mkdir()
    mock_series(multi,False)
    load(multi)
    assert page.locator('.gapShow').count()==2 and '2 层' in text() and '1 层' in text(),text()
    click('.gapShow')
    before=images()
    page.locator('.gapShow').last.click()
    wait("!document.querySelector('.gapLoading')")
    assert images()!=before
    close()
    fixture(multi/'valid',311)
    load(multi)
    assert page.input_value('#workflow')=='single'
    assert page.locator('#seriesPlan option').count()==1
    click('#gapView')
    assert '2 处异常' in text()
    close()
    print('PASS multiple gaps, independent valid selection',flush=True)
    root=profile/'split'
    a,b=root/'A',root/'B'
    fixture(a,313)
    b.mkdir()
    raw=(a/'313_2.dcm').read_bytes()
    (a/'313_2.dcm').unlink()
    load(root)
    assert page.locator('.gapShow').count()>=1 and '不可自动修复' in text()
    close()
    (b/'313_2.dcm').write_bytes(raw)
    (b/'copy.dcm').write_bytes((a/'313_0.dcm').read_bytes())
    load(root)
    assert '已聚合 2 个目录' in page.inner_text('#routeInfo')
    page.select_option('#qcProfile','native')
    click('#qcOnly')
    wait("document.querySelector('#qcPanel').open")
    assert '4 个唯一层面' in text() and '1 份副本' in text(),text()
    close()
    (a/'313_3.dcm').unlink()
    click('#qcOnly')
    wait("document.querySelector('#qcPanel').open")
    assert '清单已改变' in text(),text()
    assert not errors,errors
    print('PASS restore original, merge, deduplicate, stale read blocked',flush=True)

if __name__=='__main__':
    harness.check=check
    harness.run(configure)
