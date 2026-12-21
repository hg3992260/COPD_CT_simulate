"""Check the local report with networking blocked."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import sys
root=Path(__file__).resolve().parent
out=root/'results/phase_testing'
test='--partial' in sys.argv
pagepath=out/('preview.html' if test else 'review.html')
with sync_playwright() as pw:
    try:browser=pw.chromium.launch(channel="msedge",headless=True)
    except Exception:browser=pw.chromium.launch(headless=True)
    page=browser.new_page(viewport={'width':1380,'height':900})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.route('https://**/*',lambda route:route.abort())
    page.goto(pagepath.as_uri())
    assert not errors,errors
    for name in page.locator('a[href$=".csv"], a[href$=".json"]').evaluate_all('(els)=>els.map(x=>x.getAttribute("href"))'):
        assert (out/name).is_file(),name
    count=page.locator('#mainTable tbody tr').count()
    print('main',count,'controls',page.locator('#fixed tbody tr').count())
    assert test or count==11 and page.locator('#fixed tbody tr').count()==10
    assert page.locator('#phantoms tbody tr').count()==2
    page.screenshot(path=str(root/'build/phase_testing/check.png'))
    page.select_option('#case','S03')
    page.select_option('#region','left_lung')
    page.fill('#query','LAA')
    assert page.locator('#fields tbody tr').count()>=1
    assert '左肺' in page.locator('#fields tbody').inner_text()
    page.fill('#query','fSAD')
    assert page.locator('#fields tbody tr').count()==0
    for width in (1360,390):
        page.set_viewport_size({'width':width,'height':850})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
    assert not errors,errors
    browser.close()
    print('offline report checks passed')
