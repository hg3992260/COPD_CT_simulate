"""Check JSON round trips, wrong-case rejection and undo across layers in an isolated renderer."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import base64
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    page=browser.new_page(viewport=dict(width=1160,height=800))
    page.set_content('<dialog style="width:94vw;height:90vh"><div></div></dialog>')
    module='data:text/javascript;base64,'+base64.b64encode(Path('renderer/js/contour.js').read_bytes()).decode()
    page.evaluate("""async url=>{
        const {initContours}=await import(url)
        window.lung={
            save:async s=>{window.saved=JSON.parse(s);return true},
            file:async()=>JSON.stringify(window.saved),
            slice:async ([key,axis,z])=>{
                const arr=new Uint8Array(5*64*64)
                arr.fill(3,4*64*64)
                return btoa(String.fromCharCode(...arr))
            }}
        const d=document.querySelector('dialog')
        window.edit=initContours(d,async(ch,z)=>{window.submitted=[ch,z]})
        edit({editor:{key:'case1',format:'lungstation-contours-1',runs:[]},stack:{shape:[3,64,64],spacing:[2,1,1]},qc:{insp:{analysisSlices:[1,3]}}},0)
    }""",module)
    def click(k):page.locator('#'+k).click(timeout=3000)
    click('erase');click('image');click('write')
    saved=page.evaluate('saved')
    assert len(saved['runs'])>10
    click('next');click('image')
    assert '2 层' in page.inner_text('#stats')
    click('prev');click('undo')
    assert page.input_value('#z')=='2' and '1 层' in page.inner_text('#stats')
    click('all')
    assert page.is_disabled('#apply')
    page.evaluate("saved.key='case2'")
    click('read')
    assert '匹配' in page.inner_text('#message') and page.is_disabled('#apply')
    page.evaluate("saved.key='case1'")
    click('read')
    assert page.input_value('#z')=='1'
    click('apply')
    assert page.evaluate('submitted')==[saved,0]
    print('PASS save, import, wrong case, cross-layer history and apply')
    browser.close()
