"""Run a complete forced single-series desktop calculation on an authorized copy with a gap."""
import json
import shutil
import sys
from pathlib import Path
import tempfile
import numpy as np
import test_offline as harness
import source_qc as src
import preprocess as pp


def check(page,device,profile,args):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr,seconds=160):
        for _ in range(4*seconds):
            if errors:raise RuntimeError(errors)
            if page.evaluate(expr):return
            page.wait_for_timeout(250)
        raise TimeoutError(expr)
    def click(s):page.locator(s).first.click(timeout=20000)
    wait('window.__FA_READY&&window.lungAtlas?.cases.length>0')
    page.locator('#station x-tab').nth(1).click()
    wait("document.querySelector('#qcPanel').open")
    assert page.is_checked('#spacingQC')
    assert '3 层' in page.inner_text('#qcBody'),page.inner_text('#qcBody')[:220]
    assert not (profile/'offline-cache/qct').exists()
    print('PASS reject missing planes',flush=True)
    click('.forceNow')
    wait("!document.querySelector('#spacingQC').checked")
    wait("document.querySelector('#task').hidden && (document.querySelector('#regional button')||document.querySelector('#qcPanel').open)",4200)
    if page.locator('#qcPanel').is_visible():raise RuntimeError(page.inner_text('#qcBody')[:300])
    assert page.locator('#regional button').count()==8
    assert '强制计算' in page.inner_text('#qcView')
    folder,=(profile/'temp').glob('lung-view-*')
    hu=np.load(folder/'HU.npy',mmap_mode='r')
    lobes=np.load(folder/'RawLobes.npy',mmap_mode='r')
    info=json.loads((folder/'info.json').read_text())
    print('shape and spacing (z,y,x)',info['shape'],info['spacing'],flush=True)
    assert len(hu)==expected[0] and abs(info['spacing'][0]-expected[1])<1e-5
    assert set(np.unique(lobes))==set(range(6))
    laa=100*np.count_nonzero((hu<-950)&(lobes>0))/np.count_nonzero(lobes)
    tlv=np.count_nonzero(lobes)*np.prod(info['spacing'])/1000
    summary=[float(v.replace(',','')) for v in page.locator('#summary b').all_inner_texts()]
    assert np.allclose(summary[:2],[tlv,laa],atol=.001,rtol=0)
    assert summary[2]>0
    del hu,lobes
    click('#qcView')
    text=page.inner_text('#qcBody')
    assert '强制计算 · Z 跨度' in text and '实测' in text and '估算' in text
    click('#qcDismiss')
    print('PASS forced quantitative result',expected,summary,flush=True)
    (profile/'force.json').write_text(json.dumps(dict(layers=expected[0],median=expected[1],tlv=tlv,laa=laa,tbv=summary[2])))
    click('#spacingQC')
    wait("document.querySelector('#qcPanel').open")
    assert '疑似缺层' in page.inner_text('#qcBody') and page.input_value('#workflow')==''
    assert not errors
    print('PASS strict mode restored')

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=Path(sys.argv[4]).resolve().parent) as tmp:
        headers,=src.scan(sys.argv[5])[0].values()
        order,meta=pp.inspect(headers)
        expected=(len(order)-3,meta['inputSpacing'][2])
        for j,k in enumerate(order):
            if len(order)//2<=j<len(order)//2+3:continue
            shutil.copyfile(headers[k].filename,Path(tmp)/f'{j:05}.dcm')
        harness.check=check
        harness.run(lambda profile:(profile/'config.json').write_text(json.dumps(dict(dataRoot=tmp)),encoding='utf8'))
