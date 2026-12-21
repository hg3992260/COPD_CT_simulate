"""Exercise actual Electron controls and backend IPC in a new offline profile."""
import test_offline as launcher
from phase_inventory import roots,ROOT
import sys,time,shutil
from pathlib import Path
def check(page,device,profile,cases):
    def until(expression,timeout=180000):
        deadline=time.monotonic()+timeout/1000
        while time.monotonic()<deadline:
            if page.evaluate(expression):return
            page.wait_for_timeout(250)
        raise AssertionError((expression,errors))
    page.set_default_timeout(180000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    until('Boolean(window.lung&&window.__FA_READY&&document.querySelector("#workflow"))')
    assert page.locator('#station x-tab').count()==2
    page.locator('#station x-tab').nth(1).click()
    page.wait_for_selector('#qct')
    page.evaluate("()=>{window.eventsQ=[];window.lung.progress(t=>window.eventsQ.push(t))}")
    def import_dir(path,mode):
        page.evaluate("path=>{window.atlasFolder=path;window.atlasUid='';document.querySelector('#take').click()}",str(path))
        until("()=>document.querySelector('#workflow').value!==''||document.querySelector('#qcPanel').open")
        assert not page.locator('#qcPanel').is_visible(),page.locator('#qcBody').inner_text()
        assert page.input_value('#workflow')==mode,page.input_value('#workflow')
        print('Identified',mode,flush=True)
    def start():
        page.locator('#runQ').click()
        until("()=>document.querySelector('#runQ').textContent==='开始计算'",timeout=1800000)
        assert not page.locator('#qcPanel').is_visible(),page.locator('#qcBody').inner_text()[:280]
        assert page.locator('#regional button').count()>0,page.locator('#qnote').inner_text()
    def preflight():
        page.locator('#qcOnly').click()
        page.wait_for_selector('#qcPanel[open]')
        assert page.locator('#qcBody h3').count()==2,page.locator('#qcBody').inner_text()[:280]
        page.locator('#qcDismiss').click()
        page.locator('#qcPanel').wait_for(state='hidden')
    if device=='cpu':
        page.select_option('#deviceQ','cpu')
        import_dir(roots['IN'],'single')
        start()
        assert page.locator('#regional button').count()==8
        assert page.evaluate("window.eventsQ.some(t=>t.includes('CPU'))")
        assert not page.locator('#compareView').is_visible()
        assert page.locator('#mapQ option').count()==3
        print('Fresh CPU complete',page.locator('#summary').inner_text().replace('\n',' '),flush=True)
    else:
        import_dir(roots['EX'],'single')
        assert page.locator('#workflow option[value=respiratory]').is_disabled()
        import_dir(ROOT/'build/phase_testing/synthetic','respiratory')
        page.uncheck('#autoQ')
        page.select_option('#qcProfile','native')
        page.locator('#runQ').click()
        assert '核实' in page.locator('#qnote').inner_text()
        page.check('#paired')
        start()
        assert 'PRM' in page.locator('#mapQ').inner_text()
        print('Synthetic paired view PASS',flush=True)
        import_dir(roots['S06'],'contrast')
        assert page.input_value('#qcProfile')=='wide'
        assert page.locator('#workflow option[value=spectral]').is_disabled()
        assert page.locator('#workflow option[value=respiratory]').is_disabled()
        preflight()
        page.select_option('#workflow','single')
        assert 'Lung20' in page.locator('#routeInfo').inner_text()
        import_dir(roots['S01'],'spectral')
        assert page.locator('#seriesPlan option').count()==2
        assert '静脉期' in page.locator('#routeInfo').inner_text()
        page.select_option('#workflow','contrast')
        assert '动脉期' in page.locator('#routeInfo').inner_text()
        assert page.locator('#bound0').is_disabled()
        page.select_option('#workflow','spectral')
        assert not page.locator('#bound0').is_disabled()
        assert not page.locator('#paired').is_visible()
        page.screenshot(path=str(profile/'route.png'))
        if 'full' in cases:
            for f in (ROOT/'build/phase_testing/cache/qct').glob('*/*.nii.gz'):
                if f.name not in ('anatomy.nii.gz','tree.nii.gz'):continue
                target=profile/'offline-cache/qct'/f.parent.name/f.name
                target.parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(f,target)
            for mode in ('spectral','contrast'):
                page.select_option('#workflow',mode)
                start()
                assert page.locator('#comparePanel').is_visible()
                n=page.locator('#compareBody tr').count()
                assert n==41 if mode=='spectral' else n>100
                page.screenshot(path=str(profile/(mode+'.png')))
                page.locator('#compareClose').click()
                page.locator('#comparePanel').wait_for(state='hidden')
                assert 'PRM' not in page.locator('#mapQ').inner_text()
                page.locator('#compareView').click()
                page.locator('#compareClose').click()
                page.locator('#comparePanel').wait_for(state='hidden')
                print(mode,n,'rows including header',flush=True)
        else:preflight()
        if 'installed' in cases:
            import_dir(roots['IN'],'single')
            page.evaluate("()=>{window.eventsQ=[]}")
            start()
            assert page.locator('#regional button').count()==8
            assert page.evaluate("window.eventsQ.some(t=>t.includes('GPU')||t.includes('CPU'))")
            assert page.locator('#mapQ option').count()==3
            import re,json
            text=' '.join(page.locator('#summary').inner_text().split())
            print('Fresh automatic EXE complete',text,flush=True)
            observed=float(re.search(r'([0-9.]+) %',text)[1])
            ref=json.loads((ROOT/'results/phase_testing/IN.json').read_text(encoding='utf8'))['data']['whole_lung']['LAA']
            assert abs(observed-ref)<.1,(observed,ref)
            from regression_routes import catalog,request
            p=request(catalog('S06')['contrast'][0],'respiratory')
            msg=page.evaluate("async p=>{try{await window.lung.run({...p,paired:true});return ''}catch(e){return e.message}}",p)
            assert '禁止吸呼' in msg
            print('Installed forced AV blocked')
    assert not errors,errors
    print('PASS',flush=True)
if __name__=='__main__':
    launcher.check=check
    launcher.run()
