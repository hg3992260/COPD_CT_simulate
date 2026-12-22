"""Exercise both CSV data providers and switching comparison series using a synthetic study."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import base64
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    page=browser.new_page()
    page.set_content('<dialog><div></div></dialog>')
    def module(file):
        code=Path('renderer/js/'+file+'.js').read_text(encoding='utf-8-sig')
        if file=='boundary':code=code.replace('./metrics.js',module('metrics'))
        return 'data:text/javascript;base64,'+base64.b64encode(code.encode()).decode()
    page.evaluate("""async url=>{
      const {initBoundary}=await import(url)
      const dialog=document.querySelector('dialog')
      const open=initBoundary(dialog,{whole_lung:'全肺'},r=>window.csv=r)
      const data=(LAA)=>({whole_lung:{TLV:30,LAA}})
      const counts=[10,1,10,2,1,1,1,0,0]
      window.lung={slice:async ([name])=>{window.lastPlane=name;return btoa('\\0'.repeat(20))}}
      const sample={data:data(10),comparisonData:data(20),qc:{insp:{mode:'mapped'}},stack:{shape:[3,2,2]},
            boundary:{counts,deltaLowML:1,deltaML:0,deltaPP:10,volumePP:0,lowPP:10,
             slices:[{instance:'26',index:2,z:15,counts,pp:10}],data:data(20),otherData:data(15)}}
      sample.modelBoundary={...sample.boundary,model:{label:'3 mm',referenceLabel:'1.5 mm'},dice:.95}
      window.reopen=async models=>{
        dialog.querySelector('div').shadowRoot.querySelector('#done').click()
        await open(sample,true,2,models)
      }
      window.delayClose=()=>{
        const close=dialog.close.bind(dialog)
        dialog.close=()=>new Promise(resolve=>setTimeout(()=>{close();resolve()},60))
      }
      open(sample,false,2)
    }""",module('boundary'))
    page.locator('#series').select_option('other')
    page.locator('#changed').check()
    assert page.locator('#metrics tbody tr').count()==1
    page.locator('#exportRows').click()
    r=page.evaluate('csv')
    assert len(r)==5 and [row[-2] for row in r if row[2]=='LAA']==[10,-5]
    page.locator('#exportSlices').click()
    s=page.evaluate('csv')
    assert s[1][:3]==[2,'26',15] and s[1][-1]==10 and len(s[0])==len(s[1])
    for i,models in enumerate((True,False,True,False)):
        if i==2:page.evaluate('delayClose()')
        page.evaluate('which=>reopen(which)',models)
        page.wait_for_timeout(100)
        assert page.locator('#msg').text_content()==''
        assert page.evaluate("lastPlane")==('ModelBoundary' if models else 'Boundary')
        assert page.evaluate("document.querySelector('dialog>div').shadowRoot.querySelector('figure canvas').width")==2
    print('PASS immediate switching between model review and smoothing')
    browser.close()
    print('PASS CSV providers, comparison series and filters')
