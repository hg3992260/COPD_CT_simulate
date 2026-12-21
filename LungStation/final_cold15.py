"""Regenerate local reports and test the pixel paths in a fresh browser."""
import time,traceback,json,sys,subprocess,hashlib
from pathlib import Path
from publish15 import base,read,metrics,writepage
from report15 import report
from book15 import create
from playwright.sync_api import sync_playwright
def command(script,*args):
    subprocess.run([sys.executable,'-X','utf8','-u',script,*args],check=True)
if __name__=='__main__':
    while not all((base/f'CASE_{i:02d}'/f).is_file() for i in range(1,7) for f in ('control.json','audit.json')):
        time.sleep(20)
    print('All results present',time.ctime(),flush=True)
    command('verify_view.py','all')
    db,fields=metrics()
    assert len(db)==6
    writepage(db)
    create(db,fields)
    report(db)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        page=browser.new_page(viewport={'width':1366,'height':950})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto((base/'复核报告.html').resolve().as_uri())
        assert page.locator('table').count()>=6 and page.evaluate('document.images[0].naturalWidth')>0
        for file in page.locator('a').evaluate_all('nodes=>nodes.map(n=>n.getAttribute("href"))'):
            assert (base/file.split('?')[0]).is_file(),file
        page.locator('a').get_by_text('92',exact=True).count()
        page.locator('a[href*="z=92"]').first.click()
        for i in range(100):
            if page.evaluate('typeof ct!=="undefined"&&!!ct'):break
            page.wait_for_timeout(100)
        assert page.input_value('#z')=='92' and page.input_value('#scope')=='fixed'
        assert page.evaluate("!!ct&&document.querySelector('#msg').textContent===''")
        assert not errors,errors
        browser.close()
    print('PASS · 6 pairs, workbook, all CT planes, contribution links',time.ctime(),flush=True)
