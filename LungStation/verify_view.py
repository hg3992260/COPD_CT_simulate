from playwright.sync_api import sync_playwright
from pathlib import Path
from publish15 import metrics,writepage,base
import sys,json,hashlib
db,_=metrics()
assert db
writepage(db)
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    page=browser.new_page(viewport={'width':1400,'height':930})
    errors=[]
    page.on('pageerror',lambda x:errors.append(str(x)))
    page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
    page.goto((base/'逐层对比.html').resolve().as_uri())
    def ready():
        for _ in range(150):
            if errors:raise AssertionError(errors)
            if page.evaluate('!!ct && !document.getElementById("msg").textContent'):return
            page.wait_for_timeout(100)
        raise AssertionError(page.inner_text('#msg'))
    ready()
    for name,d in db.items():
        page.get_by_role('button',name=name,exact=True).click()
        ready()
        original=page.input_value('#z')
        if name=='CASE_04':
            page.screenshot(path=str(base/'第4例_独立运行.png'),full_page=True)
            page.select_option('#scope','fixed')
            ready()
            page.click('#peak')
            ready()
            page.screenshot(path=str(base/'第4例_固定模型.png'),full_page=True)
            page.click('#focus')
            page.screenshot(path=str(base/'第4例_边界放大.png'))
            page.select_option('#scope','repeat')
            ready()
            page.select_option('#scope','actual')
            ready()
        page.click('#numbers')
        assert page.locator('#metrics tbody tr').count()==len(d['metrics'])
        page.click('#layers')
        ready()
        for z in [1,d['size'][2],int(original)]:
            page.evaluate('z=>load(z-1)',z)
            ready()
            assert page.input_value('#z')==str(z)
        page.click('#home')
        for mode in ['both','plain','diff']:
            page.select_option('#third',mode)
        if 'all' in sys.argv:
            counts=page.evaluate("""async ()=>{
              let count=0,changed=0
              for(let z=0;z<item.size[2];z++){
                await load(z)
                if(!ct||ct.length!==w*h)throw Error('Slice '+z)
                let aa=0,bb=0,la=0,lb=0
                for(let i=0;i<ct.length;i++){
                  if(A[i]){aa++;if(ct[i]<-950)la++}
                  if(B[i]){bb++;if(ct[i]<-950)lb++}
                  if(A[i]!==B[i])changed++
                }
                if(item.actual.slices[z].slice(0,4).join()!=[aa,la,bb,lb].join())throw Error('Voxel mismatch '+z)
                count++
              }
              return [count,changed]
            }""")
            assert counts==[d['size'][2],sum(d['actual']['counts'][i] for i in [4,6,8])]
            print(name,'rendered, recounted',counts,flush=True)
        print(name,'PASS',original,flush=True)
    assert not errors,errors
    browser.close()
